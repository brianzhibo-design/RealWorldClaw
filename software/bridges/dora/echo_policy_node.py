#!/usr/bin/env python3
"""Safe zero-motion hold / gentle simulation wave example policy node for `dora-rs`.

Defaults to `RWC_POLICY_MODE=hold` (emits keepalive `ping` only, zero actuation).
Optional `RWC_POLICY_MODE=sim_wave` strictly verifies `telem.simulation is True`
and `not telem.estop` before emitting tiny clamped neck-pan targets (`<= 5.0 deg`).
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
from pathlib import Path
from typing import Any

_COMMON_DIR = Path(__file__).resolve().parent.parent / "common"
if str(_COMMON_DIR) not in sys.path:
    sys.path.insert(0, str(_COMMON_DIR))

from rwc_udp_codec import (  # noqa: E402
    URDF_REVOLUTE_JOINT_NAMES,
    BridgeCodecError,
    DualSide,
    RwcBridgeCommand,
    RwcBridgeTelemetry,
    cmd_look_at,
    cmd_ping,
)

MAX_SIM_WAVE_AMPLITUDE_DEG = 5.0


class EchoPolicyAdapter:
    """Pure-stdlib policy logic testable without `dora-rs` installed."""

    def __init__(self, *, mode: str = "hold", amplitude_deg: float = 3.0) -> None:
        if mode not in ("hold", "sim_wave"):
            raise ValueError(f"unsupported RWC_POLICY_MODE {mode!r}; expected 'hold' or 'sim_wave'")
        self.mode = mode
        amp = float(amplitude_deg)
        if not math.isfinite(amp) or amp < 0.0:
            raise ValueError("amplitude_deg must be finite and >= 0")
        self.amplitude_deg = min(amp, MAX_SIM_WAVE_AMPLITUDE_DEG)
        self.ticks = 0

    def step(self, telemetry_bytes: bytes) -> RwcBridgeCommand:
        """Produce the next validated command from a `rwc.bridge.telemetry.v1` datagram."""
        telem = RwcBridgeTelemetry.decode_bytes(telemetry_bytes)
        self.ticks += 1

        # Default hold mode or any non-simulation / E-STOP telemetry never actuates.
        if self.mode != "sim_wave" or not telem.simulation or telem.estop:
            return cmd_ping(self.ticks)

        yaw = round(self.amplitude_deg * math.sin(self.ticks * 0.15), 3)
        return cmd_look_at(self.ticks, yaw_deg=yaw, pitch_deg=0.0, speed_deg_s=30.0)


def run_self_test() -> dict[str, Any]:
    """Verify hold mode, sim_wave clamping, and refusal to actuate non-sim/estop frames."""
    base_telem = RwcBridgeTelemetry(
        seq=1,
        t_us=20_000,
        mode="sim-only",
        safety_state="armed",
        simulation=True,
        joint_names=URDF_REVOLUTE_JOINT_NAMES,
        joint_positions_deg=(0.0,) * 12,
        joints_fresh=True,
        tcp_mm=DualSide(left=(-88.6, 158.1, 425.2), right=(88.6, 158.1, 425.2)),
        gripper_width_mm=DualSide(left=56.0, right=56.0),
        gripper_force_n=DualSide(left=0.0, right=0.0),
        base_vel=(0.0, 0.0, 0.0),
        ibat_ma=1200,
        estop=False,
        faults=(),
        vetbook_incident_count=0,
    )
    hold = EchoPolicyAdapter(mode="hold")
    c_hold = hold.step(base_telem.encode_bytes())

    wave = EchoPolicyAdapter(mode="sim_wave", amplitude_deg=20.0)  # clamped to 5.0 deg
    c_wave = wave.step(base_telem.encode_bytes())

    # Refuse actuation when simulation=False or estop=True.
    hw_telem = RwcBridgeTelemetry(**{**base_telem.__dict__, "simulation": False})
    estop_telem = RwcBridgeTelemetry(**{**base_telem.__dict__, "estop": True})
    c_hw = wave.step(hw_telem.encode_bytes())
    c_estop = wave.step(estop_telem.encode_bytes())

    ok = (
        c_hold.cmd == "ping"
        and c_wave.cmd == "look_at"
        and abs(float(c_wave.params["yaw_deg"])) <= MAX_SIM_WAVE_AMPLITUDE_DEG
        and c_hw.cmd == "ping"
        and c_estop.cmd == "ping"
    )
    return {
        "ok": ok,
        "hold_cmd": c_hold.cmd,
        "sim_wave_cmd": c_wave.cmd,
        "sim_wave_yaw_deg": c_wave.params.get("yaw_deg"),
        "non_sim_blocked_to_ping": c_hw.cmd == "ping",
        "estop_blocked_to_ping": c_estop.cmd == "ping",
    }


def run_dora_loop(mode: str, amplitude_deg: float) -> int:
    try:
        from dora import Node  # type: ignore[import-not-found]
    except ImportError as exc:
        print(
            "echo_policy_node: optional dependency `dora-rs` is not installed. "
            "Install it (`pip install dora-rs`) or run `--dry-run` for offline verification.",
            file=sys.stderr,
        )
        raise SystemExit(2) from exc

    node = Node()
    policy = EchoPolicyAdapter(mode=mode, amplitude_deg=amplitude_deg)
    for event in node:
        etype = event.get("type")
        if etype == "STOP":
            break
        if etype == "INPUT" and event.get("id") == "rwc_telemetry":
            raw = event.get("value")
            payload = bytes(raw) if isinstance(raw, (bytes, bytearray, memoryview)) else str(raw).encode("utf-8")
            try:
                cmd = policy.step(payload)
            except BridgeCodecError:
                continue
            node.send_output("rwc_command", cmd.encode_bytes())
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Safe hold / sim_wave Dora example node for RWC-H1A.")
    ap.add_argument(
        "--mode",
        choices=("hold", "sim_wave"),
        default=os.environ.get("RWC_POLICY_MODE", "hold"),
        help="policy mode (default: hold)",
    )
    ap.add_argument(
        "--amplitude-deg",
        type=float,
        default=float(os.environ.get("RWC_WAVE_AMPLITUDE_DEG", "3.0")),
        help="sim_wave neck yaw amplitude in degrees (clamped <= 5.0 deg)",
    )
    ap.add_argument(
        "--dry-run",
        "--self-test",
        dest="self_test",
        action="store_true",
        help="run offline self-test without dora-rs installed",
    )
    ap.add_argument("--json", action="store_true", help="emit JSON output for --self-test")
    args = ap.parse_args(argv)

    if args.self_test:
        report = run_self_test()
        if args.json:
            print(json.dumps(report, indent=2))
        else:
            print(
                f"echo_policy_node self-test: ok={report['ok']} hold={report['hold_cmd']} "
                f"wave={report['sim_wave_cmd']} non_sim_safe={report['non_sim_blocked_to_ping']}"
            )
        return 0 if report["ok"] else 1

    return run_dora_loop(args.mode, args.amplitude_deg)


if __name__ == "__main__":
    raise SystemExit(main())
