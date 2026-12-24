#!/usr/bin/env python3
"""Thin `dora-rs` bridge node connecting `rwc-pilot --bridge-udp` to a Dora dataflow.

Runs with pure Python stdlib for `--self-test` / `--dry-run`.
Lazy-imports `dora` (`pip install dora-rs`) only when launched inside a live Dora dataflow.

Design stage / host simulation notice:
No physical RWC-H1A robot has been printed, energized, or field-tested yet.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

_COMMON_DIR = Path(__file__).resolve().parent.parent / "common"
if str(_COMMON_DIR) not in sys.path:
    sys.path.insert(0, str(_COMMON_DIR))

from rwc_udp_codec import (  # noqa: E402
    DEFAULT_BRIDGE_ADDR,
    BridgeCodecError,
    MockRwcBridgeServer,
    RwcBridgeAck,
    RwcBridgeCommand,
    RwcBridgeTelemetry,
    RwcUdpClient,
    cmd_estop,
)


def _decode_event_json(raw: Any) -> dict[str, Any]:
    """Extract a JSON object from raw bytes, UTF-8 str, dict, or Arrow-like sequence."""
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, (bytes, bytearray, memoryview)):
        data = bytes(raw)
    elif isinstance(raw, str):
        data = raw.encode("utf-8")
    elif hasattr(raw, "to_pylist"):
        py_list = raw.to_pylist()
        if len(py_list) == 1 and isinstance(py_list[0], (bytes, str)):
            return _decode_event_json(py_list[0])
        data = bytes(py_list)
    else:
        raise BridgeCodecError(f"unsupported Dora payload type: {type(raw).__name__}")
    obj = json.loads(data.decode("utf-8"))
    if not isinstance(obj, dict):
        raise BridgeCodecError("Dora command payload must be a JSON object")
    return obj


class RwcDoraBridgeAdapter:
    """Pure-stdlib bridge adapter between `RwcUdpClient` and Dora input/output events."""

    def __init__(
        self,
        target_addr: str = DEFAULT_BRIDGE_ADDR,
        *,
        timeout_ms: int = 250,
        keepalive_ms: int = 200,
    ) -> None:
        self.client = RwcUdpClient(target_addr)
        self.timeout_s = max(0.05, timeout_ms / 1000.0)
        self.keepalive_s = max(0.05, keepalive_ms / 1000.0)
        self._last_ping_t = 0.0
        self.commands_forwarded = 0
        self.commands_rejected = 0

    def handle_tick(self, now: float | None = None) -> list[tuple[str, bytes]]:
        """Send periodic keepalive ping and return `(output_id, json_bytes)` emissions."""
        t = time.monotonic() if now is None else now
        if self._last_ping_t == 0.0 or (t - self._last_ping_t) >= self.keepalive_s:
            self.client.ping()
            self._last_ping_t = t

        emissions: list[tuple[str, bytes]] = []
        for msg in self.client.poll_datagrams():
            if isinstance(msg, RwcBridgeTelemetry):
                emissions.append(("rwc_telemetry", msg.encode_bytes()))
                names, pos_rad_m = msg.urdf_joint_state_rad_m()
                joint_payload = json.dumps(
                    {
                        "seq": msg.seq,
                        "t_us": msg.t_us,
                        "joint_names": list(names),
                        "positions_rad_m": [round(v, 6) for v in pos_rad_m],
                        "estop": msg.estop,
                        "stale": False,
                    },
                    separators=(",", ":"),
                    allow_nan=False,
                ).encode("utf-8")
                emissions.append(("rwc_joint_positions_rad", joint_payload))
            elif isinstance(msg, RwcBridgeAck):
                emissions.append(("rwc_ack", msg.encode_bytes()))
        return emissions

    def handle_command_payload(self, raw: Any) -> RwcBridgeCommand | None:
        """Validate and forward a Dora `rwc_command` event onto UDP (`estop` bypasses seq)."""
        try:
            obj = _decode_event_json(raw)
        except (BridgeCodecError, ValueError, UnicodeDecodeError):
            self.commands_rejected += 1
            return None

        cmd_name = obj.get("cmd")
        if cmd_name == "estop":
            reason = str(obj.get("reason", "dora_estop"))
            cmd = cmd_estop(reason=reason)
            self.client.send_command(cmd)
            self.commands_forwarded += 1
            return cmd

        obj = dict(obj)
        obj["seq"] = self.client.next_seq()
        try:
            cmd = RwcBridgeCommand.from_dict(obj)
        except BridgeCodecError:
            self.commands_rejected += 1
            return None

        self.client.send_command(cmd)
        self.commands_forwarded += 1
        return cmd

    def close(self) -> None:
        self.client.close()


def run_self_test() -> dict[str, Any]:
    """Offline 127.0.0.1 loopback self-test requiring zero `dora` installation."""
    with MockRwcBridgeServer(mode="sim-only", telemetry_hz=100.0) as server:
        adapter = RwcDoraBridgeAdapter(server.addr_str, timeout_ms=250, keepalive_ms=50)
        try:
            telem_seen = 0
            joints_seen = 0
            ack_seen = 0
            for _ in range(20):
                for out_id, payload in adapter.handle_tick():
                    if out_id == "rwc_telemetry":
                        telem_seen += 1
                    elif out_id == "rwc_joint_positions_rad":
                        decoded = json.loads(payload.decode("utf-8"))
                        if len(decoded["joint_names"]) == 16 and len(decoded["positions_rad_m"]) == 16:
                            joints_seen += 1
                    elif out_id == "rwc_ack":
                        ack_seen += 1
                if telem_seen >= 2 and joints_seen >= 2 and ack_seen >= 1:
                    break
                time.sleep(0.01)

            cmd_ok = adapter.handle_command_payload({"cmd": "arm"}) is not None
            estop_ok = adapter.handle_command_payload({"cmd": "estop", "reason": "self_test"}) is not None
            bad_rejected = adapter.handle_command_payload({"cmd": "look_at", "yaw_deg": float("nan"), "pitch_deg": 0.0}) is None
            time.sleep(0.03)
            adapter.handle_tick()
            estop_reflected = bool(
                adapter.client.latest_telemetry is not None and adapter.client.latest_telemetry.estop
            )
            ok = (
                telem_seen >= 2
                and joints_seen >= 2
                and ack_seen >= 1
                and cmd_ok
                and estop_ok
                and bad_rejected
                and estop_reflected
            )
            return {
                "ok": ok,
                "mode": "offline_mock_loopback_no_dora_required",
                "telem_seen": telem_seen,
                "joints_16dof_seen": joints_seen,
                "ack_seen": ack_seen,
                "commands_forwarded": adapter.commands_forwarded,
                "commands_rejected": adapter.commands_rejected,
                "estop_reflected": estop_reflected,
            }
        finally:
            adapter.close()


def run_dora_loop(target_addr: str, timeout_ms: int, keepalive_ms: int) -> int:
    try:
        from dora import Node  # type: ignore[import-not-found]
    except ImportError as exc:
        print(
            "rwc_dora_node: optional dependency `dora-rs` is not installed. "
            "Install it (`pip install dora-rs`) to run inside `dora up`, "
            "or run with `--self-test` for zero-dependency loopback verification.",
            file=sys.stderr,
        )
        raise SystemExit(2) from exc

    node = Node()
    adapter = RwcDoraBridgeAdapter(
        target_addr, timeout_ms=timeout_ms, keepalive_ms=keepalive_ms
    )
    try:
        for event in node:
            etype = event.get("type")
            if etype == "STOP":
                break
            if etype != "INPUT":
                continue
            eid = event.get("id")
            if eid == "tick":
                for out_id, payload in adapter.handle_tick():
                    node.send_output(out_id, payload)
            elif eid == "rwc_command":
                adapter.handle_command_payload(event.get("value"))
    finally:
        adapter.close()
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="RealWorldClaw dora-rs thin UDP bridge node.")
    ap.add_argument(
        "--target",
        default=os.environ.get("RWC_BRIDGE_ADDR", DEFAULT_BRIDGE_ADDR),
        help="rwc-pilot --bridge-udp HOST:PORT",
    )
    ap.add_argument(
        "--timeout-ms",
        type=int,
        default=int(os.environ.get("RWC_BRIDGE_TIMEOUT_MS", "250")),
        help="telemetry staleness threshold in ms",
    )
    ap.add_argument(
        "--keepalive-ms",
        type=int,
        default=int(os.environ.get("RWC_KEEPALIVE_MS", "200")),
        help="keepalive ping interval in ms",
    )
    ap.add_argument(
        "--dry-run",
        "--self-test",
        dest="self_test",
        action="store_true",
        help="run offline stdlib loopback self-test without dora-rs installed",
    )
    ap.add_argument("--json", action="store_true", help="emit JSON output for --self-test")
    args = ap.parse_args(argv)

    if args.self_test:
        report = run_self_test()
        if args.json:
            print(json.dumps(report, indent=2))
        else:
            print(
                f"rwc_dora_node self-test: ok={report['ok']} telem={report['telem_seen']} "
                f"joints16={report['joints_16dof_seen']} estop={report['estop_reflected']}"
            )
        return 0 if report["ok"] else 1

    return run_dora_loop(args.target, args.timeout_ms, args.keepalive_ms)


if __name__ == "__main__":
    raise SystemExit(main())
