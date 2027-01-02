"""USB console for the RWC bench. Requires pyserial. Never activates field outputs or cellular."""

import argparse
import json
import time
from contextlib import ExitStack

FACES = ("idle", "listen", "think", "speak", "ok", "fault", "sleep")


def open_port(name):
    from serial import Serial

    port = Serial(port=None, baudrate=115200, timeout=0.2, write_timeout=1)
    port.dtr = False
    port.rts = False
    port.port = name
    port.open()
    return port


def exchange(port, cmd, key, timeout=2):
    port.reset_input_buffer()
    port.write((cmd + "\n").encode("ascii"))
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        line = port.read_until(b"\n", 4608)
        if not line.startswith(b"{"):
            continue
        try:
            obj = json.loads(line)
        except (ValueError, UnicodeError):
            continue
        if isinstance(obj, dict) and key in obj:
            return obj
    raise TimeoutError(f"{port.port} no valid reply to {cmd}")


def identify(port, board):
    data = exchange(port, "status", "board", 4)
    if data["board"] != board:
        raise ValueError(f"Expected {board} on {port.port}")
    return data


def choose(port, face):
    if face not in (*FACES, "auto"):
        raise ValueError("Invalid face")
    if exchange(port, "face " + face, "ok")["ok"] is not True:
        raise RuntimeError("Unexpected reply")


def pair_check(node, nova=None, prism=None):
    displays = {k: v for k, v in [("nova", nova), ("prism", prism)] if v is not None}
    if not displays:
        raise ValueError("Attach Nova, Prism or both")
    result = []
    if not identify(node, "node1")["display_ap"]:
        raise RuntimeError("Node-1 AP unavailable")
    for name, port in displays.items():
        data = identify(port, name)
        if not data.get("wifi") or data.get("pending_restart"):
            raise RuntimeError(name + " check pairing, panel selection and restart")
        if data.get("test"):
            raise RuntimeError(name + " leave calibration mode before test")
    try:
        for port in displays.values():
            choose(port, "auto")
        for state in ("listen", "think", "speak", "ok", "idle"):
            choose(node, state)
            start = time.monotonic()
            pending = dict(displays)
            latencies = {}
            while pending and time.monotonic() - start < 18:
                for name, port in list(pending.items()):
                    data = identify(port, name)
                    if data.get("link") and data.get("face") == state and not data.get("test") and data.get("spi_tx"):
                        latencies[name] = round((time.monotonic() - start) * 1000)
                        del pending[name]
                if pending:
                    time.sleep(0.25)
            if pending:
                raise TimeoutError("No matching telemetry for " + state + " on " + ", ".join(pending))
            result.append({"state": state, "reported_ms": latencies})
    finally:
        choose(node, "auto")
    return {"pair_telemetry": result, "optics": "requires visual inspection"}


def main():
    p = argparse.ArgumentParser(description="One paired kit per test. No cellular commands.")
    p.add_argument("--node", required=True, help="Node-1 J3 serial port")
    p.add_argument("--nova", help="Nova J101 USB serial port")
    p.add_argument("--prism", help="Prism J101 USB serial port")
    group = p.add_mutually_exclusive_group()
    group.add_argument("--face", choices=(*FACES, "auto"))
    group.add_argument("--check", action="store_true")
    args = p.parse_args()
    if args.check and not (args.nova or args.prism):
        p.error("--check requires --nova or --prism")
    with ExitStack() as stack:
        node = stack.enter_context(open_port(args.node))
        nova = stack.enter_context(open_port(args.nova)) if args.nova else None
        prism = stack.enter_context(open_port(args.prism)) if args.prism else None
        time.sleep(2)
        if args.check:
            data = pair_check(node, nova, prism)
        else:
            data = {"node": identify(node, "node1")}
            if args.face:
                choose(node, args.face)
                time.sleep(1.5)
                data["node"] = identify(node, "node1")
            if nova:
                data["nova"] = identify(nova, "nova")
            if prism:
                data["prism"] = identify(prism, "prism")
        print(json.dumps(data, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
