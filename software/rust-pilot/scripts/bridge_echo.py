#!/usr/bin/env python3
"""Minimal zero-dependency UDP listener/command reference for `rwc-pilot --bridge-udp`.

Works with Python 3 stdlib only (no ROS 2 / CycloneDDS / pip packages required).
Use this as the 10-line starting template for ROS 2 (`rclpy`), `dora-rs`, or Foxglove shims.
"""

from __future__ import annotations

import argparse
import json
import socket
import sys


def parse_host_port(spec: str) -> tuple[str, int]:
    host, _, port_s = spec.rpartition(":")
    if not host or not port_s:
        raise argparse.ArgumentTypeError(f"expected HOST:PORT, got {spec!r}")
    return host, int(port_s)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Subscribe to rwc-pilot UDP JSON telemetry/acks.")
    ap.add_argument("--target", default="127.0.0.1:9450", help="rwc-pilot --bridge-udp HOST:PORT")
    ap.add_argument("--listen", default="127.0.0.1:0", help="local bind HOST:PORT")
    ap.add_argument("--count", type=int, default=5, help="telemetry frames to receive before exit")
    ap.add_argument("--timeout", type=float, default=2.0, help="socket receive timeout in seconds")
    ap.add_argument(
        "--send-cmd",
        choices=("ping", "arm", "estop"),
        default="ping",
        help="initial command sent to register as peer (default: ping)",
    )
    ap.add_argument("--json", action="store_true", help="print raw JSON lines")
    args = ap.parse_args(argv)

    target = parse_host_port(args.target)
    listen = parse_host_port(args.listen)
    cmd = {"seq": 0 if args.send_cmd == "estop" else 1, "cmd": args.send_cmd}
    if args.send_cmd == "estop":
        cmd["reason"] = "bridge_echo_estop"

    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.bind(listen)
        sock.settimeout(args.timeout)
        sock.sendto(json.dumps(cmd).encode("utf-8"), target)

        received = 0
        while received < args.count:
            try:
                data, _ = sock.recvfrom(4096)
            except TimeoutError:
                print(f"timed out after {received}/{args.count} telemetry frames", file=sys.stderr)
                return 1
            msg = json.loads(data.decode("utf-8"))
            if msg.get("schema") == "rwc.bridge.telemetry.v1":
                received += 1
            if args.json:
                print(json.dumps(msg, separators=(",", ":")))
            elif msg.get("schema") == "rwc.bridge.ack.v1":
                print(f"[ack] seq={msg['seq']} ok={msg['ok']} code={msg['code']} msg={msg['message']}")
            else:
                joints = dict(zip(msg["joint_names"], msg["joint_positions_deg"]))
                print(
                    f"[telem #{msg['seq']}] state={msg['safety_state']} mode={msg['mode']} "
                    f"j_r_s1={joints.get('j_r_s1', 0.0):.1f}deg "
                    f"grip_r={msg['gripper_force_n']['right']:.2f}N estop={msg['estop']}"
                )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
