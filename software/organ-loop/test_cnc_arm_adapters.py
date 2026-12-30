#!/usr/bin/env python3
"""Pure-stdlib unittest suite for Open CNC (grblHAL) & Open Robotic Arm (SO-101) Protocol Adapters.

Uses local loopback `http.server` mocks and in-memory serial/bus mock transports to verify:
  1. GRBL/grblHAL status report parsing (`Idle`, `Run`, `Hold`, `Alarm`, `Door:1`, `Pn:D`, `WCO`).
  2. Strict RWUP v1 UNS topic format (`rwc/{site}/{cell}/{device}/{channel}`) & schema conformance.
  3. CNC G-code dry-run safety validator (bounds `180x150x65 mm`, RPM `<=12000`, feed `<=1500 mm/min`,
     arc sweep bounds, unguarded `M6`/`T` tool changes, unsafe/unknown M-codes, `$` commands, path & time estimate).
  4. Fail-closed SSRF blocking & secret redaction on both `GrblHalAdapter` and `OpenArmKinematicsAdapter`.
  5. Lock-free real-time CNC `feed_hold` (`!`) and `estop_reset` (`\\x18`) without actuation gate vs
     strictly gated `start_spindle` / `run_job` (requiring `actuate=True`, token, fresh telemetry, door closed).
  6. SO-101 6-DOF arm telemetry, analytical FK table-plane Z-collision rejection, joint limits,
     angular velocity, over-temp (`>65 C`), over-torque (`>80%`), over-voltage (`>14.8V` & `>48V`),
     lock-free instant `disable_all_torque` E-STOP, and RWUP v1 UNS emission.
  7. CLI execution (`validate-gcode`, `validate-trajectory`, `demo-uns`).
"""

from __future__ import annotations

import json
import pathlib
import re
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

sys.dont_write_bytecode = True

HERE = pathlib.Path(__file__).resolve().parent
REPO_ROOT = HERE.parent.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from cnc_arm_adapters import (  # noqa: E402
    CONFIRM_ARM_TRAJECTORY,
    CONFIRM_CNC_RUN_JOB,
    CONFIRM_CNC_SPINDLE,
    GRBL_ESTOP_RESET_BYTE,
    GRBL_FEED_HOLD_BYTE,
    SO101_JOINT_NAMES,
    ArmSafetyError,
    ArmSafetyLimits,
    CncProtocolError,
    CncSafetyError,
    CncSafetyLimits,
    GrblHalAdapter,
    HardwareAdapterError,
    MockFeetechArmTransport,
    MockGrblSerialTransport,
    OpenArmKinematicsAdapter,
    compute_so101_forward_kinematics,
    parse_grbl_status,
    validate_arm_trajectory,
    validate_cnc_gcode,
)
from open_printer_adapters import ActuationGateError, UnsafeUrlError  # noqa: E402

RWUP_SCHEMA_PATH = REPO_ROOT / "schemas" / "rwc-edge-uns.v1.schema.json"


class _MockServerHarness:
    """Reusable local loopback ThreadingHTTPServer with request recording."""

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
                content_type = "application/json"
                for hk, hv in (extra_headers or {}).items():
                    if hk.lower() == "content-type":
                        content_type = hv
                    else:
                        self.send_header(hk, hv)
                if status == 204 or payload is None:
                    self.end_headers()
                    return
                if isinstance(payload, (dict, list)):
                    data = json.dumps(payload).encode("utf-8")
                else:
                    data = str(payload).encode("utf-8")
                    if "Content-Type" not in (extra_headers or {}):
                        content_type = "text/plain; charset=utf-8"
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self) -> None:  # noqa: N802
                self._handle("GET")

            def do_POST(self) -> None:  # noqa: N802
                self._handle("POST")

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


def _safe_arm_pose(**overrides: float) -> dict[str, float]:
    base = {
        "shoulder_pan": 0.0,
        "shoulder_lift": 20.0,
        "elbow_flex": 30.0,
        "wrist_flex": 15.0,
        "wrist_roll": 0.0,
        "gripper": 15.0,
    }
    base.update(overrides)
    return base


class TestGrblHalCncAdapter(unittest.TestCase):
    # ------------------------------------------------------------------
    # 1. GRBL Status Report Parsing (`Idle`, `Run`, `Hold`, `Alarm`, `Door:1`)
    # ------------------------------------------------------------------

    def test_parse_grbl_status_variants_and_rwup_uns_topics(self) -> None:
        t_idle = parse_grbl_status("<Idle|MPos:0.000,0.000,25.000|FS:0,0>")
        self.assertEqual(t_idle.state, "idle")
        self.assertEqual(t_idle.raw_state, "Idle")
        self.assertIsNone(t_idle.substate)
        self.assertEqual(t_idle.mpos_mm, (0.0, 0.0, 25.0))
        self.assertEqual(t_idle.feed_rate_mm_min, 0.0)
        self.assertEqual(t_idle.spindle_rpm, 0.0)
        self.assertTrue(t_idle.door_closed)
        self.assertFalse(t_idle.alarm_active)
        self.assertEqual(t_idle.safety_alerts, [])

        t_run = parse_grbl_status(
            "<Run|MPos:45.125,30.500,12.000|WCO:5.000,5.000,0.000|FS:850,10500|Ov:100,100,100|A:S>"
        )
        self.assertEqual(t_run.state, "run")
        self.assertEqual(t_run.mpos_mm, (45.125, 30.5, 12.0))
        self.assertEqual(t_run.wpos_mm, (40.125, 25.5, 12.0))
        self.assertEqual(t_run.feed_rate_mm_min, 850.0)
        self.assertEqual(t_run.spindle_rpm, 10500.0)
        self.assertEqual(t_run.overrides_pct, (100, 100, 100))
        self.assertEqual(t_run.accessories, ("S",))
        self.assertTrue(t_run.door_closed)

        t_hold = parse_grbl_status("<Hold:0|MPos:10.000,20.000,15.000|Bf:15,128|FS:0,8000|Pn:H>")
        self.assertEqual(t_hold.state, "hold")
        self.assertEqual(t_hold.substate, 0)
        self.assertEqual(t_hold.buffer_state, (15, 128))
        self.assertEqual(t_hold.active_pins, ("H",))
        self.assertTrue(t_hold.door_closed)

        t_idle_door_pin = parse_grbl_status("<Idle|MPos:0.000,0.000,25.000|FS:0,0|Pn:D>")
        self.assertFalse(t_idle_door_pin.door_closed)
        self.assertTrue(any("door" in a.lower() for a in t_idle_door_pin.safety_alerts))

        t_alarm = parse_grbl_status("<Alarm|MPos:0.000,0.000,0.000|FS:0,0|Pn:XYZ>")
        self.assertEqual(t_alarm.state, "alarm")
        self.assertTrue(t_alarm.alarm_active)
        self.assertEqual(t_alarm.active_pins, ("X", "Y", "Z"))
        self.assertTrue(any("ALARM" in a for a in t_alarm.safety_alerts))

        t_door = parse_grbl_status("<Door:1|MPos:12.000,18.000,20.000|FS:0,0|Pn:D>")
        self.assertEqual(t_door.state, "door")
        self.assertEqual(t_door.substate, 1)
        self.assertFalse(t_door.door_closed)
        self.assertIn("D", t_door.active_pins)
        self.assertTrue(any("door" in a.lower() for a in t_door.safety_alerts))

        # Malformed or unknown GRBL status must fail closed
        for bad in ("Idle|MPos:0,0,0", "<Bogus|MPos:0,0,0>", "<Idle|FS:0,0>", "<Idle|MPos:NaN,0,0>"):
            with self.assertRaises(CncProtocolError):
                parse_grbl_status(bad)

        # Verify strict RWUP v1 UNS topic format & schema compliance
        schema = json.loads(RWUP_SCHEMA_PATH.read_text(encoding="utf-8"))
        topic_re = re.compile(schema["$defs"]["UnsTopic"]["pattern"])
        ts_re = re.compile(schema["$defs"]["UtcTimestamp"]["pattern"])

        topics = t_run.to_rwup_uns_topics("lab0", "cell1", "mill-0")
        self.assertEqual(
            set(topics.keys()),
            {
                "rwc/lab0/cell1/mill-0/telemetry",
                "rwc/lab0/cell1/mill-0/status",
                "rwc/lab0/cell1/mill-0/estop",
            },
        )
        for topic_key, rec in topics.items():
            self.assertRegex(topic_key, topic_re)
            self.assertEqual(set(rec.keys()), {"payload", "updated_at", "age_s", "stale", "provenance"})
            self.assertRegex(rec["updated_at"], ts_re)
            self.assertFalse(rec["stale"])
        self.assertEqual(topics["rwc/lab0/cell1/mill-0/telemetry"]["payload"]["spindle_rpm"], 10500.0)
        self.assertEqual(
            set(topics["rwc/lab0/cell1/mill-0/estop"]["payload"].keys()),
            {"state", "latched", "reason"},
        )

        # Full EdgeSnapshot conforms to schema required fields
        snap = t_run.to_rwup_edge_snapshot("lab0", "cell1", "mill-0")
        self.assertEqual(snap["schema"], "rwc.uns.v1")
        self.assertEqual(snap["topic_count"], 3)
        self.assertEqual(snap["devices"], ["mill-0"])
        self.assertFalse(snap["any_stale"])

        # Invalid UNS segment rejected fail-closed
        with self.assertRaises(ValueError):
            t_run.to_rwup_uns_topics("bad/site", "cell1", "mill-0")

    # ------------------------------------------------------------------
    # 2. CNC G-code Dry-Run Safety Validator
    # ------------------------------------------------------------------

    def test_validate_cnc_gcode_accepts_safe_and_estimates_path_and_duration(self) -> None:
        safe_job = "\n".join(
            [
                "% ; Safe RWC Mill-0 aluminum pocket pass",
                "G21 G90 G17 G54",
                "G0 X10 Y10 Z30",
                "M3 S10000",
                "G4 P1.5 ; spindle spin-up dwell",
                "G1 Z5 F300",
                "G1 X110 Y10 F900",
                "G1 X110 Y60",
                "G2 X100 Y70 I-10 J0 F600",
                "G0 Z30",
                "M5",
                "M30",
            ]
        )
        res = validate_cnc_gcode(safe_job)
        self.assertTrue(res.ok)
        self.assertTrue(res.safe)
        self.assertEqual(res.violations, [])
        self.assertEqual(res.max_spindle_rpm, 10000.0)
        self.assertEqual(res.max_feed_mm_min, 900.0)
        self.assertGreater(res.rapid_length_mm, 30.0)
        self.assertGreater(res.cutting_length_mm, 180.0)
        self.assertAlmostEqual(res.total_path_length_mm, res.rapid_length_mm + res.cutting_length_mm, places=2)
        self.assertGreater(res.estimated_duration_s, 15.0)
        self.assertEqual(res.bounds_mm["max_x"], 110.0)
        self.assertEqual(res.bounds_mm["max_y"], 70.0)

    def test_validate_cnc_gcode_rejects_bounds_rpm_feed_toolchange_and_unsafe_mcodes(self) -> None:
        # Work-envelope overflow (default 180x150x65 mm) in G90, G91, negative Z, and arc bulge
        out_of_bounds = "\n".join(
            [
                "G21 G90",
                "G0 X185 Y10 Z10",
                "G1 X10 Y155 Z10 F500",
                "G1 X10 Y10 Z70 F500",
                "G1 X10 Y10 Z-2 F500",
                "G91",
                "G1 X-50 F500",
            ]
        )
        r_oob = validate_cnc_gcode(out_of_bounds)
        self.assertFalse(r_oob.ok)
        self.assertGreaterEqual(sum(1 for v in r_oob.violations if v["code"] == "OUT_OF_BOUNDS_XYZ"), 5)

        # Arc whose endpoints are in bounds but circular bulge swings past X=180
        arc_bulge = "\n".join(
            [
                "G21 G90",
                "G0 X170 Y50 Z10",
                "G2 X170 Y90 I0 J20 F500",  # center (170,70), r=20 -> CW sweeps west to X=150; CCW sweeps east to X=190!
                "G3 X170 Y50 I0 J-20 F500",
            ]
        )
        # Verify east-bulging arc past X=180 fails closed
        arc_east_oob = "G21 G90\nG0 X170 Y50 Z10\nG3 X170 Y90 I0 J20 F500\n"
        self.assertTrue(validate_cnc_gcode(arc_bulge).ok)
        r_arc = validate_cnc_gcode(arc_east_oob)
        self.assertFalse(r_arc.ok)
        self.assertEqual(r_arc.violations[0]["code"], "OUT_OF_BOUNDS_XYZ")

        # Spindle RPM > 12000 & Feed > 1500 mm/min
        fast_hot = "G21 G90\nM3 S18000\nG1 X50 Y50 Z10 F2400\nM5\n"
        r_fast = validate_cnc_gcode(fast_hot)
        self.assertFalse(r_fast.ok)
        codes_fast = {v["code"] for v in r_fast.violations}
        self.assertIn("SPINDLE_OVER_RPM", codes_fast)
        self.assertIn("FEED_OVER_LIMIT", codes_fast)

        # Unguarded tool changes (M6 / T2), unknown M-codes (M99 / M500), and embedded GRBL `$` settings
        unsafe_codes = "\n".join(
            [
                "G21 G90",
                "M3 S8000",
                "M6 T2",
                "T3",
                "M99",
                "M500",
                "$21=0",
            ]
        )
        r_mc = validate_cnc_gcode(unsafe_codes)
        self.assertFalse(r_mc.ok)
        codes_mc = {v["code"] for v in r_mc.violations}
        self.assertIn("UNGUARDED_TOOL_CHANGE", codes_mc)
        self.assertIn("UNSAFE_OR_UNKNOWN_MCODE", codes_mc)
        self.assertIn("UNSAFE_CONTROLLER_COMMAND", codes_mc)

        # Guarded tool change succeeds ONLY when allow_tool_change=True, spindle OFF, and Z >= safe height
        guarded_limits = CncSafetyLimits(allow_tool_change=True, tool_change_safe_z_mm=20.0)
        self.assertFalse(validate_cnc_gcode("G21 G90\nM3 S6000\nG0 Z30\nM6 T2\n", guarded_limits).ok)
        self.assertFalse(validate_cnc_gcode("G21 G90\nM5\nG0 Z5\nM6 T2\n", guarded_limits).ok)
        self.assertTrue(validate_cnc_gcode("G21 G90\nM5\nG0 Z25\nM6 T2\nM3 S6000\nM5\n", guarded_limits).ok)

        # Hard ceiling enforcement on CncSafetyLimits
        with self.assertRaises(ValueError):
            CncSafetyLimits(max_spindle_rpm=24000.0)
        with self.assertRaises(ValueError):
            CncSafetyLimits(max_feed_mm_min=3000.0)
        with self.assertRaises(ValueError):
            CncSafetyLimits(max_voltage_v=120.0)

    # ------------------------------------------------------------------
    # 3. SSRF Blocking, Lock-Free E-STOP/Feed-Hold vs Strictly Gated Actuation
    # ------------------------------------------------------------------

    def test_cnc_ssrf_blocking_and_secret_redaction(self) -> None:
        for bad_url in (
            "http://169.254.169.254/latest/meta-data/",
            "http://metadata.google.internal/",
            "http://100.64.0.10/command",
            "http://[::ffff:169.254.169.254]/",
            "http://[fd00:ec2::254]/",
            "file:///etc/passwd",
            "http://user:pass@127.0.0.1:8080",
            "http://192.168.1.40:8080",
            "https://cnc.public-shop.example",
        ):
            with self.assertRaises(UnsafeUrlError, msg=f"Should reject {bad_url}"):
                GrblHalAdapter(bad_url)

        # Redirect to metadata IP blocked fail-closed & API key never leaked
        secret = "grbl-super-secret-token-7788"

        def hostile_routes(req: dict[str, Any]) -> tuple[int, Any, dict[str, str]]:
            if req["path"].startswith("/command"):
                return 302, None, {"Location": "http://169.254.169.254/latest/meta-data/"}
            return 403, {"error": f"bad key {secret}"}, {}

        with _MockServerHarness(hostile_routes) as srv:
            adapter = GrblHalAdapter(srv.base_url, api_key=secret)
            self.assertNotIn(secret, repr(adapter))
            with self.assertRaises(UnsafeUrlError):
                adapter.get_telemetry()
            with self.assertRaises(HardwareAdapterError) as ctx:
                adapter.feed_hold()
            self.assertNotIn(secret, str(ctx.exception))

    def test_cnc_lockfree_realtime_stop_and_gated_spindle_job_http_and_serial(self) -> None:
        # Part A: HTTP/WebUI bridge mock server
        state = {"status_line": "<Idle|MPos:0.000,0.000,25.000|FS:0,0>"}

        def routes(req: dict[str, Any]) -> tuple[int, Any, dict[str, str]]:
            if req["path"].startswith("/command?commandText=%3F"):
                return 200, state["status_line"], {"Content-Type": "text/plain"}
            if req["path"] == "/api/v1/realtime":
                return 200, {"accepted": True, "byte_hex": req["body"]["byte_hex"]}, {}
            if req["path"] == "/api/v1/command":
                return 200, {"ok": True, "received": req["body"]}, {}
            return 404, {"error": "not found"}, {}

        with _MockServerHarness(routes) as srv:
            cnc = GrblHalAdapter(srv.base_url, telemetry_ttl_s=10.0)

            # 1. Lock-free feed_hold ('!') & estop_reset ('\x18') ALWAYS allowed without actuation gate,
            #    even while _io_lock is held!
            with cnc._io_lock:
                hold_res = cnc.feed_hold(reason="tool_chatter")
                estop_res = cnc.estop_reset(reason="emergency_button")
            self.assertTrue(hold_res["ok"] and hold_res["lock_free"] and not hold_res["gated"])
            self.assertEqual(hold_res["byte_hex"], "21")
            self.assertTrue(estop_res["ok"] and estop_res["lock_free"] and estop_res["estop_latched"])
            self.assertEqual(estop_res["byte_hex"], "18")

            # 2. Spindle-start refuses while E-STOP latched, missing telemetry, door open, or stale
            with self.assertRaises(ActuationGateError):
                cnc.start_spindle(8000, actuate=True, confirmation_token=CONFIRM_CNC_SPINDLE)
            cnc.clear_estop_latch(operator_verified=True)

            # Refuses without telemetry polled
            with self.assertRaises(ActuationGateError):
                cnc.start_spindle(8000, actuate=True, confirmation_token=CONFIRM_CNC_SPINDLE)

            # Poll door-open telemetry -> MUST refuse!
            state["status_line"] = "<Door:1|MPos:0.000,0.000,25.000|FS:0,0|Pn:D>"
            t_door = cnc.get_telemetry()
            self.assertFalse(t_door.door_closed)
            with self.assertRaises(ActuationGateError):
                cnc.start_spindle(8000, actuate=True, confirmation_token=CONFIRM_CNC_SPINDLE)

            # Poll Idle + door closed, then test stale telemetry rejection
            t0 = time.time() - 60.0
            state["status_line"] = "<Idle|MPos:0.000,0.000,25.000|FS:0,0>"
            cnc.get_telemetry(now_ts=t0)
            with self.assertRaises(ActuationGateError):
                cnc.start_spindle(8000, actuate=True, confirmation_token=CONFIRM_CNC_SPINDLE, now_ts=t0 + 25.0)

            # Poll fresh Idle + door closed -> refuses without actuate=True / wrong token / RPM > 12000
            now = time.time()
            cnc.get_telemetry(now_ts=now)
            with self.assertRaises(ActuationGateError):
                cnc.start_spindle(8000, actuate=False, confirmation_token=CONFIRM_CNC_SPINDLE, now_ts=now + 1.0)
            with self.assertRaises(ActuationGateError):
                cnc.start_spindle(8000, actuate=True, confirmation_token="WRONG", now_ts=now + 1.0)
            with self.assertRaises(CncSafetyError):
                cnc.start_spindle(15000, actuate=True, confirmation_token=CONFIRM_CNC_SPINDLE, now_ts=now + 1.0)

            # Succeeds ONLY with explicit actuate=True + token + fresh telemetry + door closed + safe RPM
            spindle_ok = cnc.start_spindle(8000, actuate=True, confirmation_token=CONFIRM_CNC_SPINDLE, now_ts=now + 1.0)
            self.assertTrue(spindle_ok["ok"])
            self.assertEqual(spindle_ok["command"], "M3 S8000")

            # run_job refuses unsafe G-code even when all actuation gates pass
            with self.assertRaises(CncSafetyError):
                cnc.run_job(
                    "G21 G90\nM3 S19000\nG1 X250 Y10 F500\n",
                    actuate=True,
                    confirmation_token=CONFIRM_CNC_RUN_JOB,
                    now_ts=now + 1.0,
                )

            job_ok = cnc.run_job(
                "G21 G90\nG0 X10 Y10 Z20\nM3 S8000\nG1 X50 Y50 Z5 F800\nM5\nM30\n",
                actuate=True,
                confirmation_token=CONFIRM_CNC_RUN_JOB,
                now_ts=now + 1.0,
            )
            self.assertTrue(job_ok["ok"])
            self.assertEqual(job_ok["lines_sent"], 6)

            # Verify RWUP v1 ActuationEnvelope structure
            env = cnc.build_actuation_envelope(
                "lab0",
                "cell0",
                "mill0",
                command="start_job",
                confirmation_token=CONFIRM_CNC_RUN_JOB,
                now_ts=now + 1.0,
            )
            self.assertEqual(env["schema"], "rwup.actuation_envelope.v1")
            self.assertEqual(env["topic"], "rwc/lab0/cell0/mill0/actuation")
            self.assertTrue(env["telemetry_verified"])
            self.assertEqual(len(env["human_approval_token_sha256"]), 64)

        # Part B: Serial-stream mock transport
        serial_mock = MockGrblSerialTransport("<Idle|MPos:0.000,0.000,25.000|FS:0,0>")
        cnc_ser = GrblHalAdapter(serial_transport=serial_mock)
        cnc_ser.feed_hold()
        cnc_ser.estop_reset()
        self.assertEqual(serial_mock.sent_realtime, [GRBL_FEED_HOLD_BYTE, GRBL_ESTOP_RESET_BYTE])
        post_estop_telem = cnc_ser.get_telemetry()
        self.assertEqual(post_estop_telem.state, "alarm")


class TestOpenArmKinematicsAdapter(unittest.TestCase):
    # ------------------------------------------------------------------
    # 4. SO-101 6-DOF Telemetry, Forward Kinematics & RWUP v1 UNS Emission
    # ------------------------------------------------------------------

    def test_so101_normalized_telemetry_fk_and_rwup_uns_topics(self) -> None:
        mock_bus = MockFeetechArmTransport()
        arm = OpenArmKinematicsAdapter(bus_transport=mock_bus)
        telem = arm.get_telemetry()

        self.assertEqual(telem.protocol, "so101_feetech_sts3215")
        self.assertEqual(telem.state, "ready")
        self.assertEqual(tuple(telem.joints.keys()), SO101_JOINT_NAMES)
        self.assertEqual(len(telem.observation_state), 6)
        self.assertEqual(telem.joints["shoulder_pan"].servo_id, 1)
        self.assertEqual(telem.joints["gripper"].servo_id, 6)
        self.assertGreater(telem.end_effector_xyz_mm[2], 0.0)
        self.assertEqual(telem.safety_alerts, [])

        # Verify RWUP v1 UNS topic format & schema compliance
        schema = json.loads(RWUP_SCHEMA_PATH.read_text(encoding="utf-8"))
        topic_re = re.compile(schema["$defs"]["UnsTopic"]["pattern"])
        topics = arm.to_rwup_uns_topics("lab0", "cell2", "so101-arm1")
        self.assertEqual(
            set(topics.keys()),
            {
                "rwc/lab0/cell2/so101-arm1/telemetry",
                "rwc/lab0/cell2/so101-arm1/status",
                "rwc/lab0/cell2/so101-arm1/estop",
            },
        )
        for key, rec in topics.items():
            self.assertRegex(key, topic_re)
            self.assertEqual(set(rec.keys()), {"payload", "updated_at", "age_s", "stale", "provenance"})
        self.assertEqual(
            set(topics["rwc/lab0/cell2/so101-arm1/telemetry"]["payload"]["joints"].keys()),
            set(SO101_JOINT_NAMES),
        )
        self.assertEqual(topics["rwc/lab0/cell2/so101-arm1/telemetry"]["payload"]["device_class"], "robotic_arm")

    # ------------------------------------------------------------------
    # 5. SO-101 Fail-Closed Trajectory Validation (Limits, Velocity, Z-Collision, Temp, Torque, Voltage)
    # ------------------------------------------------------------------

    def test_arm_trajectory_accepts_safe_and_rejects_all_envelope_violations(self) -> None:
        safe_traj = [
            {"t_s": 0.0, "joints": _safe_arm_pose(shoulder_pan=0.0, shoulder_lift=15.0, elbow_flex=25.0)},
            {"t_s": 1.0, "joints": _safe_arm_pose(shoulder_pan=20.0, shoulder_lift=25.0, elbow_flex=35.0)},
            {"t_s": 2.0, "joints": _safe_arm_pose(shoulder_pan=30.0, shoulder_lift=20.0, elbow_flex=30.0, gripper=40.0)},
        ]
        ok_res = validate_arm_trajectory(safe_traj)
        self.assertTrue(ok_res.ok)
        self.assertTrue(ok_res.safe)
        self.assertEqual(ok_res.violations, [])
        self.assertGreater(ok_res.min_z_mm or 0.0, 100.0)
        self.assertLessEqual(ok_res.max_velocity_deg_s, 60.0)

        # 1. Mechanical joint limit exceeded (shoulder_pan=130 > 110, gripper=-25 < -10)
        bad_joint = [{"t_s": 0.0, "joints": _safe_arm_pose(shoulder_pan=130.0, gripper=-25.0)}]
        r_j = validate_arm_trajectory(bad_joint)
        self.assertFalse(r_j.ok)
        self.assertEqual(sum(1 for v in r_j.violations if v["code"] == "JOINT_LIMIT_EXCEEDED"), 2)

        # 2. Angular velocity exceeded (90 deg in 0.5 s = 180 deg/s > 60 deg/s)
        fast_traj = [
            {"t_s": 0.0, "joints": _safe_arm_pose(shoulder_pan=-45.0)},
            {"t_s": 0.5, "joints": _safe_arm_pose(shoulder_pan=45.0)},
        ]
        r_v = validate_arm_trajectory(fast_traj)
        self.assertFalse(r_v.ok)
        self.assertIn("ANGULAR_VELOCITY_EXCEEDED", {v["code"] for v in r_v.violations})

        # 3. Table-plane Z-collision (all joint angles individually inside limits, yet FK Z < 0 mm!)
        table_crash_pose = _safe_arm_pose(shoulder_lift=85.0, elbow_flex=85.0, wrist_flex=45.0)
        fk_crash = compute_so101_forward_kinematics(table_crash_pose)
        self.assertFalse(fk_crash["above_table_plane"])
        self.assertLess(fk_crash["min_z_mm"], 0.0)
        r_z = validate_arm_trajectory([{"t_s": 0.0, "joints": table_crash_pose}])
        self.assertFalse(r_z.ok)
        self.assertIn("TABLE_PLANE_COLLISION", {v["code"] for v in r_z.violations})
        self.assertNotIn("JOINT_LIMIT_EXCEEDED", {v["code"] for v in r_z.violations})

        # 4. Over-temperature (>65 C) & over-torque (>80%) rejected fail-closed
        hot_bus = MockFeetechArmTransport({"elbow_flex": {"temp_c": 69.5, "torque_pct": 86.0}})
        hot_telem = OpenArmKinematicsAdapter(bus_transport=hot_bus).get_telemetry()
        r_hot = validate_arm_trajectory(safe_traj, telemetry=hot_telem)
        self.assertFalse(r_hot.ok)
        hot_codes = {v["code"] for v in r_hot.violations}
        self.assertIn("SERVO_OVER_TEMP", hot_codes)
        self.assertIn("SERVO_OVER_TORQUE", hot_codes)

        # 5. Bus over-voltage (>14.8V nominal AND >48V RWC hard electrical safety ceiling)
        ov_16 = MockFeetechArmTransport({"shoulder_lift": {"voltage_v": 16.5}})
        r_ov16 = validate_arm_trajectory(safe_traj, telemetry=OpenArmKinematicsAdapter(bus_transport=ov_16).get_telemetry())
        self.assertFalse(r_ov16.ok)
        self.assertIn("BUS_OVER_VOLTAGE", {v["code"] for v in r_ov16.violations})

        ov_52 = MockFeetechArmTransport({"shoulder_lift": {"voltage_v": 52.0}})
        r_ov52 = validate_arm_trajectory(safe_traj, telemetry=OpenArmKinematicsAdapter(bus_transport=ov_52).get_telemetry())
        self.assertFalse(r_ov52.ok)
        self.assertIn("OVER_VOLTAGE_HARD_CEILING", {v["code"] for v in r_ov52.violations})

        # Hard ceilings on ArmSafetyLimits cannot be raised past 65C / 80% / 48V
        with self.assertRaises(ValueError):
            ArmSafetyLimits(max_servo_temp_c=80.0)
        with self.assertRaises(ValueError):
            ArmSafetyLimits(max_torque_pct=95.0)
        with self.assertRaises(ValueError):
            ArmSafetyLimits(max_bus_voltage_v=52.0)

    # ------------------------------------------------------------------
    # 6. SO-101 Lock-Free Instant Torque-Disable E-STOP, HTTP Mock & SSRF
    # ------------------------------------------------------------------

    def test_arm_http_mock_lockfree_torque_estop_and_gated_execution(self) -> None:
        # SSRF blocked on OpenArmKinematicsAdapter
        with self.assertRaises(UnsafeUrlError):
            OpenArmKinematicsAdapter("http://169.254.169.254/api")
        with self.assertRaises(UnsafeUrlError):
            OpenArmKinematicsAdapter("file:///dev/ttyUSB0")

        bus_state = MockFeetechArmTransport()

        def routes(req: dict[str, Any]) -> tuple[int, Any, dict[str, str]]:
            if req["path"] == "/api/v1/arm/telemetry":
                return 200, {"joints": bus_state.read_joints()}, {}
            if req["path"] == "/api/v1/arm/estop/torque-disable":
                return 200, bus_state.disable_all_torque(), {}
            if req["path"] == "/api/v1/arm/trajectory":
                return 200, bus_state.send_trajectory(req["body"]["waypoints"]), {}
            return 404, {"error": "not found"}, {}

        with _MockServerHarness(routes) as srv:
            arm = OpenArmKinematicsAdapter(srv.base_url)
            telem = arm.get_telemetry()
            self.assertEqual(telem.provenance, "LIVE_LAN_TELEMETRY")
            self.assertTrue(telem.torque_enabled)

            safe_wp = [{"t_s": 1.0, "joints": _safe_arm_pose(shoulder_pan=10.0, shoulder_lift=22.0, elbow_flex=35.0)}]
            # Refuses without explicit actuate + token
            with self.assertRaises(ActuationGateError):
                arm.execute_trajectory(safe_wp)
            with self.assertRaises(ActuationGateError):
                arm.execute_trajectory(safe_wp, actuate=True, confirmation_token="WRONG")

            # Refuses unsafe trajectory even when armed + confirmed
            unsafe_wp = [{"t_s": 1.0, "joints": _safe_arm_pose(shoulder_lift=85.0, elbow_flex=85.0, wrist_flex=50.0)}]
            with self.assertRaises(ArmSafetyError):
                arm.execute_trajectory(unsafe_wp, actuate=True, confirmation_token=CONFIRM_ARM_TRAJECTORY)

            # Succeeds when safe & explicitly confirmed
            exec_res = arm.execute_trajectory(safe_wp, actuate=True, confirmation_token=CONFIRM_ARM_TRAJECTORY)
            self.assertTrue(exec_res["ok"])

            # Lock-free instant torque-disable E-STOP succeeds WITHOUT actuation gate even while _io_lock is held
            with arm._io_lock:
                estop = arm.disable_all_torque(reason="human_workspace_intrusion")
            self.assertTrue(estop["ok"] and estop["lock_free"] and not estop["gated"])
            self.assertFalse(estop["torque_enabled"])
            self.assertFalse(bus_state.torque_enabled)

            # Further execution blocked while torque-disable E-STOP is latched
            with self.assertRaises(ActuationGateError):
                arm.execute_trajectory(safe_wp, actuate=True, confirmation_token=CONFIRM_ARM_TRAJECTORY)

            # Post-E-STOP RWUP v1 UNS estop channel reflects latched confirmed state
            topics = arm.to_rwup_uns_topics("lab0", "cell2", "so101-01")
            self.assertTrue(topics["rwc/lab0/cell2/so101-01/estop"]["payload"]["latched"])
            self.assertEqual(topics["rwc/lab0/cell2/so101-01/estop"]["payload"]["state"], "confirmed")

    # ------------------------------------------------------------------
    # 7. CLI Smoke Tests (`demo-uns`, `validate-gcode`, `validate-trajectory`)
    # ------------------------------------------------------------------

    def test_cli_demo_uns_and_validators(self) -> None:
        cli_path = str(HERE / "cnc_arm_adapters.py")

        # CNC demo-uns
        p_cnc = subprocess.run(
            [sys.executable, "-B", cli_path, "--device", "cnc", "--action", "demo-uns", "--json"],
            capture_output=True,
            text=True,
            timeout=15,
            check=True,
        )
        out_cnc = json.loads(p_cnc.stdout)
        self.assertTrue(out_cnc["ok"])
        self.assertEqual(out_cnc["uns_snapshot"]["schema"], "rwc.uns.v1")
        self.assertIn("rwc/lab0/cell0/mill0/telemetry", out_cnc["uns_snapshot"]["topics"])

        # Arm demo-uns
        p_arm = subprocess.run(
            [sys.executable, "-B", cli_path, "--device", "arm", "--action", "demo-uns", "--json"],
            capture_output=True,
            text=True,
            timeout=15,
            check=True,
        )
        out_arm = json.loads(p_arm.stdout)
        self.assertTrue(out_arm["ok"])
        self.assertEqual(out_arm["uns_snapshot"]["schema"], "rwc.uns.v1")
        self.assertIn("rwc/lab0/cell0/so101-01/telemetry", out_arm["uns_snapshot"]["topics"])

        with tempfile.TemporaryDirectory() as td:
            tdp = pathlib.Path(td)
            # Passing & failing CNC G-code CLI
            good_nc = tdp / "good.nc"
            good_nc.write_text("G21 G90\nG0 X10 Y10 Z20\nM3 S9000\nG1 X60 Y40 Z5 F800\nM5\nM30\n", encoding="utf-8")
            p_gc_ok = subprocess.run(
                [sys.executable, "-B", cli_path, "--device", "cnc", "--action", "validate-gcode", "--gcode-file", str(good_nc), "--json"],
                capture_output=True,
                text=True,
                timeout=15,
                check=True,
            )
            self.assertTrue(json.loads(p_gc_ok.stdout)["ok"])

            bad_nc = tdp / "bad.nc"
            bad_nc.write_text("G21 G90\nM3 S20000\nG1 X250 Y10 Z5 F2500\n", encoding="utf-8")
            p_gc_bad = subprocess.run(
                [sys.executable, "-B", cli_path, "--device", "cnc", "--action", "validate-gcode", "--gcode-file", str(bad_nc), "--json"],
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
            )
            self.assertEqual(p_gc_bad.returncode, 2)
            self.assertFalse(json.loads(p_gc_bad.stdout)["ok"])

            # Passing & failing SO-101 trajectory CLI
            traj_ok = tdp / "traj_ok.json"
            traj_ok.write_text(
                json.dumps([{"t_s": 0.0, "joints": _safe_arm_pose()}, {"t_s": 1.0, "joints": _safe_arm_pose(shoulder_pan=15.0)}]),
                encoding="utf-8",
            )
            p_tr_ok = subprocess.run(
                [sys.executable, "-B", cli_path, "--device", "arm", "--action", "validate-trajectory", "--trajectory-file", str(traj_ok), "--json"],
                capture_output=True,
                text=True,
                timeout=15,
                check=True,
            )
            self.assertTrue(json.loads(p_tr_ok.stdout)["ok"])

            traj_bad = tdp / "traj_bad.json"
            traj_bad.write_text(
                json.dumps(
                    {
                        "waypoints": [{"t_s": 0.0, "joints": _safe_arm_pose(shoulder_lift=85.0, elbow_flex=85.0, wrist_flex=50.0)}],
                        "telemetry": {"bus_voltage_v": 52.0, "max_temp_c": 72.0},
                    }
                ),
                encoding="utf-8",
            )
            p_tr_bad = subprocess.run(
                [sys.executable, "-B", cli_path, "--device", "arm", "--action", "validate-trajectory", "--trajectory-file", str(traj_bad), "--json"],
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
            )
            self.assertEqual(p_tr_bad.returncode, 2)
            bad_tr_json = json.loads(p_tr_bad.stdout)
            self.assertFalse(bad_tr_json["ok"])
            codes = {v["code"] for v in bad_tr_json["violations"]}
            self.assertIn("TABLE_PLANE_COLLISION", codes)
            self.assertIn("OVER_VOLTAGE_HARD_CEILING", codes)
            self.assertIn("SERVO_OVER_TEMP", codes)


if __name__ == "__main__":
    unittest.main()
