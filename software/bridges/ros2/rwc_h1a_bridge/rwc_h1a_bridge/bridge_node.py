#!/usr/bin/env python3
"""Thin ROS 2 (Humble/Jazzy) UDP/JSON bridge node for `rwc-pilot --bridge-udp`.

Pure-stdlib `Ros2BridgeMapper` and `--self-test` / `--dry-run` run with zero ROS 2
installation required. Live ROS 2 execution lazy-imports `rclpy`, `sensor_msgs`,
`geometry_msgs`, `std_msgs`, and `std_srvs`.

Design stage / host simulation notice:
No physical RWC-H1A robot has been printed, energized, or field-tested yet.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any


def _ensure_common_on_path() -> None:
    env_dir = os.environ.get("RWC_BRIDGES_COMMON_DIR")
    if env_dir:
        candidate = Path(env_dir)
        if (candidate / "rwc_udp_codec.py").is_file():
            if str(candidate) not in sys.path:
                sys.path.insert(0, str(candidate))
            return
    here = Path(__file__).resolve()
    for parent in here.parents:
        for rel in (Path("common"), Path("software/bridges/common")):
            candidate = parent / rel
            if (candidate / "rwc_udp_codec.py").is_file():
                if str(candidate) not in sys.path:
                    sys.path.insert(0, str(candidate))
                return


_ensure_common_on_path()

from rwc_udp_codec import (  # noqa: E402
    DEFAULT_BRIDGE_ADDR,
    URDF_ALL_ACTUATED_JOINT_NAMES,
    URDF_REVOLUTE_JOINT_NAMES,
    BridgeCodecError,
    MockRwcBridgeServer,
    RwcBridgeCommand,
    RwcBridgeTelemetry,
    RwcUdpClient,
    cmd_drive_base,
    cmd_estop,
    cmd_look_at,
    cmd_move_arm,
    rad_to_deg_list,
)

STD_GRAVITY_M_S2 = 9.80665


class Ros2BridgeMapper:
    """Stateless pure-stdlib conversions between `rwc-pilot` UDP datagrams and ROS 2 messages."""

    @staticmethod
    def stamp_from_us(t_us: int) -> tuple[int, int]:
        if t_us < 0:
            raise BridgeCodecError(f"negative timestamp t_us={t_us}")
        sec = t_us // 1_000_000
        nanosec = (t_us % 1_000_000) * 1_000
        return (sec, nanosec)

    @classmethod
    def telemetry_to_joint_state_dict(cls, telem: RwcBridgeTelemetry) -> dict[str, Any]:
        """Map `rwc.bridge.telemetry.v1` to `sensor_msgs/JointState` fields (16 URDF joints)."""
        sec, nanosec = cls.stamp_from_us(telem.t_us)
        names, positions = telem.urdf_joint_state_rad_m()
        return {
            "header": {
                "stamp": {"sec": sec, "nanosec": nanosec},
                "frame_id": "base_link",
            },
            "name": list(names),
            "position": list(positions),
            "velocity": [],
            "effort": [],
        }

    @classmethod
    def telemetry_to_imu_dict(cls, telem: RwcBridgeTelemetry) -> dict[str, Any]:
        """Map `rwc.bridge.telemetry.v1` to `sensor_msgs/Imu` fields (`imu_link`, REP-145)."""
        sec, nanosec = cls.stamp_from_us(telem.t_us)
        wz_rad_s = math.radians(telem.base_vel[2])
        return {
            "header": {
                "stamp": {"sec": sec, "nanosec": nanosec},
                "frame_id": "imu_link",
            },
            "orientation": {"x": 0.0, "y": 0.0, "z": 0.0, "w": 1.0},
            # REP-145: first covariance element -1.0 marks orientation as unprovided on UDP summary.
            "orientation_covariance": [-1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0],
            "angular_velocity": {"x": 0.0, "y": 0.0, "z": wz_rad_s},
            "angular_velocity_covariance": [0.0] * 9,
            "linear_acceleration": {"x": 0.0, "y": 0.0, "z": STD_GRAVITY_M_S2},
            "linear_acceleration_covariance": [0.0] * 9,
        }

    @staticmethod
    def joint_target_array_to_commands(
        rad_values: list[float] | tuple[float, ...],
        next_seq: Callable[[], int],
        *,
        arm_speed_deg_s: float = 40.0,
        neck_speed_deg_s: float = 60.0,
    ) -> list[RwcBridgeCommand]:
        """Convert 12-DOF `Float64MultiArray` targets (radians) into `look_at` + dual `move_arm`."""
        if len(rad_values) != len(URDF_REVOLUTE_JOINT_NAMES):
            raise BridgeCodecError(
                f"expected {len(URDF_REVOLUTE_JOINT_NAMES)} joint targets in radians "
                f"({URDF_REVOLUTE_JOINT_NAMES}), got {len(rad_values)}"
            )
        deg_values = rad_to_deg_list(rad_values)
        return [
            cmd_look_at(
                next_seq(),
                yaw_deg=deg_values[0],
                pitch_deg=deg_values[1],
                speed_deg_s=neck_speed_deg_s,
            ),
            cmd_move_arm(
                next_seq(),
                side="right",
                q_deg=deg_values[2:7],
                speed_deg_s=arm_speed_deg_s,
            ),
            cmd_move_arm(
                next_seq(),
                side="left",
                q_deg=deg_values[7:12],
                speed_deg_s=arm_speed_deg_s,
            ),
        ]

    @staticmethod
    def cmd_vel_to_command(
        vx_m_s: float,
        vy_m_s: float,
        wz_rad_s: float,
        next_seq: Callable[[], int],
        *,
        ttl_ms: int = 250,
    ) -> RwcBridgeCommand:
        """Convert ROS 2 `geometry_msgs/Twist` (`m/s`, `rad/s`) into `drive_base` (`mm/s`, `deg/s`)."""
        for label, val in (("vx_m_s", vx_m_s), ("vy_m_s", vy_m_s), ("wz_rad_s", wz_rad_s)):
            if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val):
                raise BridgeCodecError(f"non-finite {label} in cmd_vel")
        return cmd_drive_base(
            next_seq(),
            vx_mm_s=float(vx_m_s) * 1000.0,
            vy_mm_s=float(vy_m_s) * 1000.0,
            wz_deg_s=math.degrees(float(wz_rad_s)),
            ttl_ms=ttl_ms,
        )

    @staticmethod
    def estop_trigger_command(reason: str = "ros2_estop_service") -> RwcBridgeCommand:
        """Convert `std_srvs/Trigger` E-STOP request into unconditional `seq=0` UDP E-STOP."""
        return cmd_estop(reason=reason)


def run_self_test() -> dict[str, Any]:
    """Offline 127.0.0.1 loopback self-test verifying ROS 2 mappings without `rclpy`."""
    with MockRwcBridgeServer(mode="sim-only", telemetry_hz=100.0) as server:
        with RwcUdpClient(server.addr_str) as client:
            client.ping()
            telem0 = client.wait_for_telemetry(timeout_s=1.0)
            if telem0 is None:
                return {"ok": False, "detail": "no telemetry received from mock server"}

            js0 = Ros2BridgeMapper.telemetry_to_joint_state_dict(telem0)
            imu0 = Ros2BridgeMapper.telemetry_to_imu_dict(telem0)

            # Arm and send 12-DOF radian targets (15 deg on j_r_s1) + cmd_vel + estop.
            arm_cmd = RwcBridgeCommand(seq=client.next_seq(), cmd="arm", params={})
            client.send_command(arm_cmd)
            arm_ack = client.wait_for_ack(seq=arm_cmd.seq, timeout_s=0.5)

            targets_rad = [0.0] * 12
            targets_rad[2] = math.radians(15.0)
            cmds = Ros2BridgeMapper.joint_target_array_to_commands(targets_rad, client.next_seq)
            for c in cmds:
                client.send_command(c)
            twist_cmd = Ros2BridgeMapper.cmd_vel_to_command(0.05, 0.0, 0.1, client.next_seq)
            client.send_command(twist_cmd)
            time.sleep(0.03)
            client.poll_datagrams()
            telem1 = client.wait_for_telemetry(timeout_s=0.5)

            estop_cmd = Ros2BridgeMapper.estop_trigger_command("ros2_self_test")
            client.send_command(estop_cmd)
            estop_ack = client.wait_for_ack(seq=0, timeout_s=0.5)
            time.sleep(0.03)
            client.poll_datagrams()
            telem2 = client.wait_for_telemetry(timeout_s=0.5)

            ok = (
                tuple(js0["name"]) == URDF_ALL_ACTUATED_JOINT_NAMES
                and len(js0["position"]) == 16
                and imu0["header"]["frame_id"] == "imu_link"
                and arm_ack is not None
                and arm_ack.ok
                and telem1 is not None
                and abs(telem1.joint_positions_deg[2] - 15.0) < 1e-2
                and abs(telem1.base_vel[0] - 50.0) < 1e-2
                and estop_ack is not None
                and estop_ack.ok
                and telem2 is not None
                and telem2.estop
            )
            return {
                "ok": ok,
                "mode": "offline_mock_loopback_no_ros2_required",
                "joint_count": len(js0["name"]),
                "imu_frame_id": imu0["header"]["frame_id"],
                "right_s1_deg_after_rad_cmd": telem1.joint_positions_deg[2] if telem1 else None,
                "base_vx_mm_s_after_twist": telem1.base_vel[0] if telem1 else None,
                "estop_reflected": telem2.estop if telem2 else False,
            }


def run_ros2_node(bridge_addr: str, rate_hz: float, keepalive_ms: int) -> int:
    try:
        import rclpy  # type: ignore[import-not-found]
        from geometry_msgs.msg import Twist  # type: ignore[import-not-found]
        from rclpy.node import Node  # type: ignore[import-not-found]
        from sensor_msgs.msg import Imu, JointState  # type: ignore[import-not-found]
        from std_msgs.msg import Float64MultiArray, String  # type: ignore[import-not-found]
        from std_srvs.srv import Trigger  # type: ignore[import-not-found]
    except ImportError as exc:
        print(
            "rwc_h1a_bridge_node: ROS 2 Python packages (`rclpy`, `sensor_msgs`, `geometry_msgs`, "
            "`std_msgs`, `std_srvs`) are not installed/sourced in this environment. "
            "Source your ROS 2 Humble/Jazzy workspace, or run `--self-test` for zero-ROS2 loopback verification.",
            file=sys.stderr,
        )
        raise SystemExit(2) from exc

    class RwcH1aRos2Node(Node):  # type: ignore[misc]
        def __init__(self) -> None:
            super().__init__("rwc_h1a_bridge_node")
            self.declare_parameter("bridge_addr", bridge_addr)
            self.declare_parameter("rate_hz", float(rate_hz))
            self.declare_parameter("keepalive_ms", int(keepalive_ms))

            addr = str(self.get_parameter("bridge_addr").value)
            hz = max(1.0, min(200.0, float(self.get_parameter("rate_hz").value)))
            ka_ms = max(50, int(self.get_parameter("keepalive_ms").value))

            self.client = RwcUdpClient(addr)
            self._keepalive_s = ka_ms / 1000.0
            self._last_ping = 0.0

            self.joint_pub = self.create_publisher(JointState, "/joint_states", 10)
            self.imu_pub = self.create_publisher(Imu, "/imu/data_raw", 10)
            self.status_pub = self.create_publisher(String, "/rwc/status_json", 10)

            self.create_subscription(
                Float64MultiArray, "/rwc/joint_targets_rad", self._on_joint_targets, 10
            )
            self.create_subscription(Twist, "/cmd_vel", self._on_cmd_vel, 10)
            self.create_service(Trigger, "/rwc/estop", self._on_estop_srv)
            self.create_timer(1.0 / hz, self._on_timer)
            self.get_logger().info(
                f"RWC-H1A thin ROS 2 bridge targeting udp://{addr} at {hz:.1f} Hz "
                "(host sim / design stage; hardware locked without --mode hardware-armed)"
            )

        def _on_timer(self) -> None:
            now = time.monotonic()
            if self._last_ping == 0.0 or (now - self._last_ping) >= self._keepalive_s:
                self.client.ping()
                self._last_ping = now

            for msg in self.client.poll_datagrams():
                if not isinstance(msg, RwcBridgeTelemetry):
                    continue
                js_d = Ros2BridgeMapper.telemetry_to_joint_state_dict(msg)
                js = JointState()
                js.header.stamp.sec = js_d["header"]["stamp"]["sec"]
                js.header.stamp.nanosec = js_d["header"]["stamp"]["nanosec"]
                js.header.frame_id = js_d["header"]["frame_id"]
                js.name = js_d["name"]
                js.position = js_d["position"]
                self.joint_pub.publish(js)

                imu_d = Ros2BridgeMapper.telemetry_to_imu_dict(msg)
                imu = Imu()
                imu.header.stamp.sec = imu_d["header"]["stamp"]["sec"]
                imu.header.stamp.nanosec = imu_d["header"]["stamp"]["nanosec"]
                imu.header.frame_id = imu_d["header"]["frame_id"]
                imu.orientation.w = imu_d["orientation"]["w"]
                imu.orientation_covariance = imu_d["orientation_covariance"]
                imu.angular_velocity.z = imu_d["angular_velocity"]["z"]
                imu.linear_acceleration.z = imu_d["linear_acceleration"]["z"]
                self.imu_pub.publish(imu)

                st = String()
                st.data = msg.encode_bytes().decode("utf-8")
                self.status_pub.publish(st)

        def _on_joint_targets(self, msg: Any) -> None:
            try:
                cmds = Ros2BridgeMapper.joint_target_array_to_commands(
                    list(msg.data), self.client.next_seq
                )
            except BridgeCodecError as exc:
                self.get_logger().warning(f"ignored invalid /rwc/joint_targets_rad: {exc}")
                return
            for cmd in cmds:
                self.client.send_command(cmd)

        def _on_cmd_vel(self, msg: Any) -> None:
            try:
                cmd = Ros2BridgeMapper.cmd_vel_to_command(
                    msg.linear.x, msg.linear.y, msg.angular.z, self.client.next_seq
                )
            except BridgeCodecError as exc:
                self.get_logger().warning(f"ignored invalid /cmd_vel: {exc}")
                return
            self.client.send_command(cmd)

        def _on_estop_srv(self, _request: Any, response: Any) -> Any:
            self.client.send_command(Ros2BridgeMapper.estop_trigger_command("ros2_estop_service"))
            response.success = True
            response.message = "unconditional E-STOP sent to rwc-pilot UDP bridge (seq=0)"
            return response

        def destroy_node(self) -> bool:
            self.client.close()
            return bool(super().destroy_node())

    rclpy.init()
    node = RwcH1aRos2Node()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.shutdown()
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="RealWorldClaw RWC-H1A thin ROS 2 UDP bridge node.")
    ap.add_argument(
        "--bridge-addr",
        default=os.environ.get("RWC_BRIDGE_ADDR", DEFAULT_BRIDGE_ADDR),
        help="rwc-pilot --bridge-udp HOST:PORT",
    )
    ap.add_argument("--rate-hz", type=float, default=50.0, help="polling/publish loop rate in Hz")
    ap.add_argument("--keepalive-ms", type=int, default=200, help="UDP ping interval in ms")
    ap.add_argument(
        "--dry-run",
        "--self-test",
        dest="self_test",
        action="store_true",
        help="run offline stdlib loopback self-test without ROS 2 installed",
    )
    ap.add_argument("--json", action="store_true", help="emit JSON output for --self-test")
    args, _unknown = ap.parse_known_args(argv)

    if args.self_test:
        report = run_self_test()
        if args.json:
            print(json.dumps(report, indent=2))
        else:
            print(
                f"rwc_h1a_bridge_node self-test: ok={report['ok']} "
                f"joints={report.get('joint_count')} estop={report.get('estop_reflected')}"
            )
        return 0 if report["ok"] else 1

    return run_ros2_node(args.bridge_addr, args.rate_hz, args.keepalive_ms)


if __name__ == "__main__":
    raise SystemExit(main())
