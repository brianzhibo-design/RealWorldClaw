#!/usr/bin/env python3
"""Pure-stdlib verification suite for `software/bridges/` (`dora-rs` + ROS 2 thin adapters).

Requires ZERO optional installs (no ROS 2, no `dora-rs`, no `numpy`, no `pyyaml`).
Optionally runs a live end-to-end UDP test against a compiled `rwc-pilot` binary when
invoked with `--with-pilot-bin <PATH>` or `RWC_PILOT_BIN=<PATH>`.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import math
import os
import re
import socket
import subprocess
import sys
import time
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
BRIDGES_ROOT = REPO_ROOT / "software" / "bridges"
COMMON_DIR = BRIDGES_ROOT / "common"
DORA_DIR = BRIDGES_ROOT / "dora"
ROS2_PKG_DIR = BRIDGES_ROOT / "ros2" / "rwc_h1a_bridge"
URDF_PATH = REPO_ROOT / "hardware" / "humanoid-a" / "description" / "rwc_h1a.urdf"
BRIDGE_RS_PATH = REPO_ROOT / "software" / "rust-pilot" / "crates" / "rwc-brain" / "src" / "bridge.rs"

for _p in (COMMON_DIR, DORA_DIR, ROS2_PKG_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import echo_policy_node  # noqa: E402
import rwc_dora_node  # noqa: E402
from rwc_h1a_bridge import bridge_node as ros2_bridge_node  # noqa: E402
from rwc_udp_codec import (  # noqa: E402
    BRIDGE_ACK_SCHEMA,
    BRIDGE_COMMAND_SCHEMA,
    BRIDGE_TELEMETRY_SCHEMA,
    MAX_BRIDGE_DATAGRAM_BYTES,
    URDF_ALL_ACTUATED_JOINT_NAMES,
    URDF_PRISMATIC_FINGER_NAMES,
    URDF_REVOLUTE_JOINT_NAMES,
    BridgeCodecError,
    DualSide,
    MockRwcBridgeServer,
    RwcBridgeAck,
    RwcBridgeCommand,
    RwcBridgeTelemetry,
    RwcUdpClient,
    cmd_arm,
    cmd_disarm,
    cmd_drive_base,
    cmd_estop,
    cmd_grip_until_force,
    cmd_look_at,
    cmd_move_arm,
    cmd_nudge_tcp,
    cmd_ping,
    cmd_resume,
    cmd_set_gripper,
    decode_datagram,
    deg_to_rad_list,
    gripper_width_mm_to_finger_m,
    load_urdf_joint_names,
    parse_host_port,
    rad_to_deg_list,
)


def _sample_telemetry(**overrides: Any) -> RwcBridgeTelemetry:
    base: dict[str, Any] = {
        "seq": 7,
        "t_us": 1_250_000,
        "mode": "sim-only",
        "safety_state": "armed",
        "simulation": True,
        "joint_names": URDF_REVOLUTE_JOINT_NAMES,
        "joint_positions_deg": (10.0, -5.0, 20.0, -15.0, 30.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0),
        "joints_fresh": True,
        "tcp_mm": DualSide(left=(-88.6, 158.1, 425.2), right=(112.4, 210.5, 448.9)),
        "gripper_width_mm": DualSide(left=56.0, right=28.0),
        "gripper_force_n": DualSide(left=0.0, right=3.25),
        "base_vel": (50.0, -10.0, 15.0),
        "ibat_ma": 1450,
        "estop": False,
        "faults": (),
        "vetbook_incident_count": 0,
    }
    base.update(overrides)
    return RwcBridgeTelemetry(**base)


def _free_loopback_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def run_live_pilot_e2e(pilot_bin: Path) -> dict[str, Any]:
    """Run a live UDP loopback E2E test against a real compiled `rwc-pilot` binary."""
    if not pilot_bin.is_file():
        raise FileNotFoundError(f"rwc-pilot binary not found: {pilot_bin}")

    port = _free_loopback_port()
    addr = f"127.0.0.1:{port}"
    proc = subprocess.Popen(
        [
            str(pilot_bin),
            "--headless",
            "--sim",
            "--bridge-udp",
            addr,
            "--mode",
            "sim-only",
            "--bridge-hz",
            "50",
            "--bridge-timeout-ms",
            "400",
            "--smoke-ms",
            "6000",
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        with RwcUdpClient(addr) as client:
            telem0: RwcBridgeTelemetry | None = None
            deadline = time.monotonic() + 2.5
            while time.monotonic() < deadline:
                client.ping()
                telem0 = client.wait_for_telemetry(timeout_s=0.15)
                if telem0 is not None:
                    break
            if telem0 is None:
                raise RuntimeError("timed out waiting for live rwc-pilot UDP telemetry")

            # Verify live telemetry maps cleanly into 16-DOF ROS 2 JointState + Imu.
            js = ros2_bridge_node.Ros2BridgeMapper.telemetry_to_joint_state_dict(telem0)
            imu = ros2_bridge_node.Ros2BridgeMapper.telemetry_to_imu_dict(telem0)
            assert tuple(js["name"]) == URDF_ALL_ACTUATED_JOINT_NAMES
            assert imu["header"]["frame_id"] == "imu_link"
            r_s1_before = telem0.joint_positions_deg[2]

            # Arm and move right arm via ROS 2 radian mapper.
            arm_c = cmd_arm(client.next_seq())
            client.send_command(arm_c)
            arm_ack = client.wait_for_ack(seq=arm_c.seq, timeout_s=0.5)
            assert arm_ack is not None and arm_ack.ok, f"arm ack failed: {arm_ack}"

            targets_rad = list(telem0.joint_positions_rad())
            targets_rad[2] = math.radians(r_s1_before + 15.0)
            for c in ros2_bridge_node.Ros2BridgeMapper.joint_target_array_to_commands(
                targets_rad, client.next_seq, arm_speed_deg_s=60.0
            ):
                client.send_command(c)
                ack = client.wait_for_ack(seq=c.seq, timeout_s=0.5)
                assert ack is not None and ack.ok, f"motion ack failed: {ack}"

            # Wait briefly for simulator integrator to move j_r_s1.
            moved_deg = 0.0
            move_deadline = time.monotonic() + 1.0
            while time.monotonic() < move_deadline:
                t_now = client.wait_for_telemetry(timeout_s=0.1)
                if t_now is not None:
                    moved_deg = abs(t_now.joint_positions_deg[2] - r_s1_before)
                    if moved_deg >= 0.5:
                        break
            assert moved_deg >= 0.5, f"expected live sim right arm movement, got {moved_deg:.3f} deg"

            # Unconditional E-STOP bypass (seq=0).
            client.send_command(cmd_estop("live_bridge_e2e_estop"))
            estop_ack = client.wait_for_ack(seq=0, timeout_s=0.5)
            assert estop_ack is not None and estop_ack.ok and estop_ack.estop

            estop_seen = False
            estop_deadline = time.monotonic() + 0.8
            while time.monotonic() < estop_deadline:
                t_es = client.wait_for_telemetry(timeout_s=0.1)
                if t_es is not None and t_es.estop:
                    estop_seen = True
                    break
            assert estop_seen, "live telemetry did not reflect E-STOP state"

            return {
                "ok": True,
                "pilot_bin": str(pilot_bin.name),
                "addr": addr,
                "urdf_joints_verified": len(js["name"]),
                "right_s1_moved_deg": round(moved_deg, 3),
                "estop_verified": estop_seen,
                "telemetry_packets_rx": client.telemetry_count,
            }
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=2.0)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=2.0)


class BridgeParityAndCodecTests(unittest.TestCase):
    def test_urdf_joint_parity_matches_rwc_h1a_urdf_and_bridge_rs(self) -> None:
        self.assertTrue(URDF_PATH.is_file(), f"missing URDF at {URDF_PATH}")
        rev, pris = load_urdf_joint_names(URDF_PATH)
        self.assertEqual(rev, URDF_REVOLUTE_JOINT_NAMES)
        self.assertEqual(len(rev), 12)
        self.assertEqual(set(pris), set(URDF_PRISMATIC_FINGER_NAMES))
        self.assertEqual(len(pris), 4)

        # Verify imu_link and finger prismatic limits [0, 0.028] directly in URDF XML.
        root = ET.parse(URDF_PATH).getroot()
        link_names = {el.attrib.get("name", "") for el in root.findall("link")}
        self.assertIn("imu_link", link_names)
        self.assertIn("base_link", link_names)
        for j in root.findall("joint"):
            if j.attrib.get("name") in URDF_PRISMATIC_FINGER_NAMES:
                lim = j.find("limit")
                self.assertIsNotNone(lim)
                assert lim is not None
                self.assertAlmostEqual(float(lim.attrib["lower"]), 0.0, places=6)
                self.assertAlmostEqual(float(lim.attrib["upper"]), 0.028, places=6)

        # Cross-check exact constants in software/rust-pilot/crates/rwc-brain/src/bridge.rs.
        rs_text = BRIDGE_RS_PATH.read_text(encoding="utf-8")
        self.assertIn(f'"{BRIDGE_TELEMETRY_SCHEMA}"', rs_text)
        self.assertIn(f'"{BRIDGE_ACK_SCHEMA}"', rs_text)
        self.assertIn(f"MAX_BRIDGE_DATAGRAM_BYTES: usize = {MAX_BRIDGE_DATAGRAM_BYTES}", rs_text)
        for jname in URDF_REVOLUTE_JOINT_NAMES:
            self.assertIn(f'"{jname}"', rs_text)

    def test_codec_roundtrip_units_and_validation_guards(self) -> None:
        telem = _sample_telemetry()
        raw = telem.encode_bytes()
        self.assertLess(len(raw), MAX_BRIDGE_DATAGRAM_BYTES)
        decoded = decode_datagram(raw)
        self.assertEqual(decoded, telem)

        names, pos = telem.urdf_joint_state_rad_m()
        self.assertEqual(names, URDF_ALL_ACTUATED_JOINT_NAMES)
        self.assertEqual(len(pos), 16)
        self.assertAlmostEqual(pos[0], math.radians(10.0), places=9)
        self.assertAlmostEqual(pos[12], 0.028, places=9)  # left 56 mm -> 0.028 m
        self.assertAlmostEqual(pos[14], 0.014, places=9)  # right 28 mm -> 0.014 m
        self.assertAlmostEqual(gripper_width_mm_to_finger_m(120.0), 0.028, places=9)
        self.assertAlmostEqual(gripper_width_mm_to_finger_m(-5.0), 0.0, places=9)

        self.assertEqual(len(deg_to_rad_list([0.0, 90.0])), 2)
        self.assertAlmostEqual(rad_to_deg_list([math.pi / 2.0])[0], 90.0, places=9)
        self.assertEqual(parse_host_port("127.0.0.1:9450"), ("127.0.0.1", 9450))

        # All 11 command builders round-trip cleanly and stay well within 2048 B.
        cmds = [
            cmd_ping(1),
            cmd_estop("operator"),
            cmd_arm(2),
            cmd_disarm(3),
            cmd_resume(4, confirmed=True),
            cmd_move_arm(5, "right", [1.0, -2.0, 3.0, 4.0, 5.0]),
            cmd_nudge_tcp(6, "left", 5.0, -5.0, 2.0),
            cmd_drive_base(7, 50.0, 0.0, 10.0, ttl_ms=250),
            cmd_set_gripper(8, "right", 30.0),
            cmd_grip_until_force(9, "left", 6.0),
            cmd_look_at(10, 5.0, -3.0),
        ]
        for c in cmds:
            c_bytes = c.encode_bytes()
            self.assertLessEqual(len(c_bytes), MAX_BRIDGE_DATAGRAM_BYTES)
            parsed = decode_datagram(c_bytes)
            self.assertEqual(parsed, c)
            # Also verify schema-free command JSON (like bridge_echo.py) decodes cleanly.
            raw_no_schema = c.encode_bytes(include_schema=False)
            parsed_no_schema = RwcBridgeCommand.decode_bytes(raw_no_schema)
            self.assertEqual(parsed_no_schema.cmd, c.cmd)
            self.assertEqual(parsed_no_schema.seq, c.seq)
            self.assertEqual(parsed_no_schema.schema, BRIDGE_COMMAND_SCHEMA)

        ack = RwcBridgeAck(seq=5, ok=True, code="OK", message="accepted", estop=False)
        self.assertEqual(decode_datagram(ack.encode_bytes()), ack)

        # Reject NaN/Inf, malformed JSON, oversize payloads, bad joint order, bad ports.
        with self.assertRaises(BridgeCodecError):
            cmd_look_at(11, float("nan"), 0.0)
        with self.assertRaises(BridgeCodecError):
            cmd_drive_base(12, float("inf"), 0.0, 0.0)
        with self.assertRaises(BridgeCodecError):
            decode_datagram(b'{"schema":"rwc.bridge.command.v1","seq":1,"cmd":"look_at","yaw_deg":NaN,"pitch_deg":0}')
        with self.assertRaises(BridgeCodecError):
            decode_datagram(b"not json")
        with self.assertRaises(BridgeCodecError):
            decode_datagram(b" " * (MAX_BRIDGE_DATAGRAM_BYTES + 1))
        with self.assertRaises(BridgeCodecError):
            _sample_telemetry(joint_names=tuple(reversed(URDF_REVOLUTE_JOINT_NAMES)))
        with self.assertRaises(BridgeCodecError):
            parse_host_port("127.0.0.1:99999")

    def test_mock_udp_loopback_permission_stale_seq_and_estop_bypass(self) -> None:
        # Read-only mode blocks arm/move_arm with E_PERMISSION, but STILL honors estop(seq=0).
        with MockRwcBridgeServer(mode="read-only", telemetry_hz=100.0) as ro_srv:
            with RwcUdpClient(ro_srv.addr_str) as client:
                p = client.ping()
                ack_p = client.wait_for_ack(seq=p.seq, timeout_s=0.5)
                self.assertIsNotNone(ack_p)
                assert ack_p is not None
                self.assertTrue(ack_p.ok)

                a = cmd_arm(client.next_seq())
                client.send_command(a)
                ack_a = client.wait_for_ack(seq=a.seq, timeout_s=0.5)
                self.assertIsNotNone(ack_a)
                assert ack_a is not None
                self.assertFalse(ack_a.ok)
                self.assertEqual(ack_a.code, "E_PERMISSION")

                # Duplicate/stale seq is rejected with E_STALE_SEQ.
                client.send_command(a)
                ack_stale = client.wait_for_ack(seq=a.seq, timeout_s=0.5)
                self.assertIsNotNone(ack_stale)
                assert ack_stale is not None
                self.assertFalse(ack_stale.ok)
                self.assertEqual(ack_stale.code, "E_STALE_SEQ")

                # E-STOP with seq=0 ALWAYS bypasses read-only & monotonicity.
                client.estop("ro_emergency")
                ack_es = client.wait_for_ack(seq=0, timeout_s=0.5)
                self.assertIsNotNone(ack_es)
                assert ack_es is not None
                self.assertTrue(ack_es.ok)
                self.assertTrue(ack_es.estop)

    def test_dora_dataflow_yaml_and_self_tests(self) -> None:
        df_path = DORA_DIR / "dataflow.yml"
        self.assertTrue(df_path.is_file())
        df_text = df_path.read_text(encoding="utf-8")
        # Zero hardcoded local user paths, expected node IDs and safe default hold mode.
        user_path_prefix = "/" + "Users" + "/"
        self.assertNotIn(user_path_prefix, df_text)
        self.assertIn("id: rwc_bridge_node", df_text)
        self.assertIn("path: rwc_dora_node.py", df_text)
        self.assertIn("id: echo_policy", df_text)
        self.assertIn("path: echo_policy_node.py", df_text)
        self.assertIn('RWC_POLICY_MODE: "hold"', df_text)
        # Validate YAML syntax via PyYAML if installed or Ruby stdlib YAML.
        if importlib.util.find_spec("yaml") is not None:
            import yaml  # type: ignore[import-not-found]

            doc = yaml.safe_load(df_text)
            self.assertEqual(len(doc["nodes"]), 2)
        else:
            res = subprocess.run(
                [
                    "ruby",
                    "-ryaml",
                    "-e",
                    'd = YAML.load_file(ARGV[0]); raise "bad" unless d["nodes"].length == 2',
                    str(df_path),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            if res.returncode != 127:  # ruby present
                self.assertEqual(res.returncode, 0, res.stderr)

        rep_bridge = rwc_dora_node.run_self_test()
        self.assertTrue(rep_bridge["ok"], rep_bridge)
        rep_policy = echo_policy_node.run_self_test()
        self.assertTrue(rep_policy["ok"], rep_policy)

    def test_ros2_package_xml_launch_and_mapper(self) -> None:
        pkg_xml = ROS2_PKG_DIR / "package.xml"
        root = ET.parse(pkg_xml).getroot()
        self.assertEqual(root.attrib.get("format"), "3")
        name_el = root.find("name")
        lic_el = root.find("license")
        self.assertIsNotNone(name_el)
        self.assertIsNotNone(lic_el)
        assert name_el is not None and lic_el is not None
        self.assertEqual(name_el.text, "rwc_h1a_bridge")
        self.assertEqual(lic_el.text, "Apache-2.0")
        exec_deps = {el.text for el in root.findall("exec_depend")}
        for req in ("rclpy", "sensor_msgs", "geometry_msgs", "std_msgs", "std_srvs", "robot_state_publisher"):
            self.assertIn(req, exec_deps)

        # Load launch file helper without requiring ROS 2 `launch` package.
        launch_path = ROS2_PKG_DIR / "launch" / "rwc_h1a_display.launch.py"
        spec = importlib.util.spec_from_file_location("rwc_h1a_display_launch", launch_path)
        self.assertIsNotNone(spec)
        assert spec is not None and spec.loader is not None
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        resolved = mod.resolve_default_urdf_path()
        self.assertEqual(resolved.resolve(), URDF_PATH.resolve())

        # Verify Ros2BridgeMapper mappings + NaN/length rejections + self-test.
        telem = _sample_telemetry()
        js = ros2_bridge_node.Ros2BridgeMapper.telemetry_to_joint_state_dict(telem)
        self.assertEqual(tuple(js["name"]), URDF_ALL_ACTUATED_JOINT_NAMES)
        self.assertEqual(len(js["position"]), 16)
        self.assertEqual(js["header"]["stamp"], {"sec": 1, "nanosec": 250_000_000})

        imu = ros2_bridge_node.Ros2BridgeMapper.telemetry_to_imu_dict(telem)
        self.assertEqual(imu["header"]["frame_id"], "imu_link")
        self.assertEqual(imu["orientation_covariance"][0], -1.0)
        self.assertAlmostEqual(imu["angular_velocity"]["z"], math.radians(15.0), places=9)

        seq_box = [0]

        def next_seq() -> int:
            seq_box[0] += 1
            return seq_box[0]

        cmds = ros2_bridge_node.Ros2BridgeMapper.joint_target_array_to_commands(
            [math.radians(5.0)] * 12, next_seq
        )
        self.assertEqual([c.cmd for c in cmds], ["look_at", "move_arm", "move_arm"])
        self.assertAlmostEqual(float(cmds[0].params["yaw_deg"]), 5.0, places=6)

        with self.assertRaises(BridgeCodecError):
            ros2_bridge_node.Ros2BridgeMapper.joint_target_array_to_commands([0.0] * 11, next_seq)
        with self.assertRaises(BridgeCodecError):
            ros2_bridge_node.Ros2BridgeMapper.cmd_vel_to_command(float("nan"), 0.0, 0.0, next_seq)

        tw = ros2_bridge_node.Ros2BridgeMapper.cmd_vel_to_command(0.1, -0.05, math.radians(20.0), next_seq)
        self.assertEqual(tw.cmd, "drive_base")
        self.assertAlmostEqual(float(tw.params["vx_mm_s"]), 100.0, places=6)
        self.assertAlmostEqual(float(tw.params["vy_mm_s"]), -50.0, places=6)
        self.assertAlmostEqual(float(tw.params["wz_deg_s"]), 20.0, places=6)

        es = ros2_bridge_node.Ros2BridgeMapper.estop_trigger_command()
        self.assertEqual(es.cmd, "estop")
        self.assertEqual(es.seq, 0)

        rep = ros2_bridge_node.run_self_test()
        self.assertTrue(rep["ok"], rep)

    def test_all_python_sources_compile_cleanly_and_hygiene(self) -> None:
        py_files = sorted(BRIDGES_ROOT.rglob("*.py"))
        self.assertGreaterEqual(len(py_files), 8)
        user_path_prefix = "/" + "Users" + "/"
        for p in py_files:
            txt = p.read_text(encoding="utf-8")
            compile(txt, str(p), "exec")
            self.assertNotIn(user_path_prefix, txt, f"local path leaked in {p}")
            self.assertIsNone(re.search(r"\b[ABC]-[0-9]{2}\b", txt), f"review ID leaked in {p}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Verify software/bridges (dora-rs + ROS 2 thin pack).")
    ap.add_argument(
        "--with-pilot-bin",
        default=os.environ.get("RWC_PILOT_BIN", ""),
        help="optional path to compiled rwc-pilot binary for live UDP E2E verification",
    )
    ap.add_argument("--json", action="store_true", help="print structured JSON summary")
    args = ap.parse_args(argv)

    suite = unittest.defaultTestLoader.loadTestsFromTestCase(BridgeParityAndCodecTests)
    runner = unittest.TextTestRunner(
        stream=sys.stderr if args.json else sys.stdout,
        verbosity=1 if args.json else 2,
    )
    result = runner.run(suite)

    live_report: dict[str, Any] | None = None
    live_ok = True
    if args.with_pilot_bin:
        try:
            live_report = run_live_pilot_e2e(Path(args.with_pilot_bin))
            live_ok = bool(live_report.get("ok"))
        except Exception as exc:
            live_report = {"ok": False, "error": str(exc)}
            live_ok = False

    overall_ok = result.wasSuccessful() and live_ok
    summary = {
        "ok": overall_ok,
        "tests_run": result.testsRun,
        "failures": len(result.failures),
        "errors": len(result.errors),
        "live_pilot_e2e": live_report,
    }
    if args.json:
        print(json.dumps(summary, indent=2))
    elif live_report is not None:
        print(f"LIVE_PILOT_E2E: {json.dumps(live_report)}")
    return 0 if overall_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
