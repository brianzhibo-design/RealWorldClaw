"""Local deterministic serial double, has no access to real devices."""

import sys
import json
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "device"))
from console import pair_check, choose, identify


class Port:
    state = "idle"

    def __init__(self, name):
        self.port = name

    def reset_input_buffer(self):
        self.lines = []

    def write(self, cmd):
        if cmd == b"status\n":
            reply = dict(board=self.port, display_ap=1, link=1, wifi=1, spi_tx=1, test=0, face=Port.state)
        else:
            verb, face = cmd.decode().split()
            assert verb == "face"
            if self.port == "node1":
                Port.state = face
            reply = {"ok": True}
        self.lines.extend([b"boot message\n", b"{bad json\n", json.dumps(reply).encode() + b"\n"])

    def read_until(self, *args):
        return self.lines.pop(0)


node, nova = Port("node1"), Port("nova")
assert len(pair_check(node, nova)["pair_telemetry"]) == 5 and Port.state == "auto"
for f in (lambda: identify(nova, "node1"), lambda: choose(node, "bad")):
    try:
        f()
    except ValueError:
        pass
    else:
        raise AssertionError
prism = Port("prism")
combined = pair_check(node, nova, prism)["pair_telemetry"]
assert len(combined) == 5 and all(set(entry["reported_ms"]) == {"nova", "prism"} for entry in combined)
assert len(pair_check(node, None, prism)["pair_telemetry"]) == 5
try:
    pair_check(node, prism, nova)
except ValueError:
    pass
else:
    raise AssertionError
assert Port.state == "auto"
print("OK: simulated Nova, Prism and both displays x5 states, model rejection and handback")
