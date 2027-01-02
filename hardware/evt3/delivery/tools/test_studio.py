"""Hardware-free integration with the native display command parser and local HTTP bridge."""

import io
import json
import os
import subprocess
import sys
import tempfile
import threading
from pathlib import Path
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from unittest.mock import patch

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root / "device"))
artwork = __import__("artwork")
companion = __import__("companion")
studio = root / "device/studio"
assert artwork.header() == (root / "device/firmware-common/cursor.h").read_text()


class Wire:
    port = "simulation"

    def __init__(self, p):
        self.p = p

    def reset_input_buffer(self):
        pass

    def write(self, cmd):
        assert len(cmd) <= 128
        self.p.stdin.write(cmd)
        self.p.stdin.flush()

    def read_until(self, *args):
        return self.p.stdout.readline()


with subprocess.Popen([sys.argv[1], "--wire"], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
    sim = Wire(proc)
    try:
        for name in ("Cursor", "Starbud", "Courier"):
            art = artwork.load_art(studio / (name + ".json"))
            assert artwork.install(sim, "nova", art)["crc"] == artwork.crc(art)
        for action in ("luma", "reset", "info"):
            artwork.install(sim, "nova", action)
        try:
            artwork.install(sim, "prism", art)
        except ValueError:
            pass
        else:
            raise AssertionError("Wrong board accepted")
    finally:
        proc.stdin.close()
    assert proc.wait(timeout=5) == 0
print("PASS Python uploader -> C firmware console x3, two resets, board guard")
with tempfile.TemporaryDirectory() as d:
    folder = Path(d)
    cfg = companion.hooks_config(folder)
    for key, face in companion.HOOKS.items():
        cmd = cfg["hooks"][key][0]["hooks"][0]["command"]
        result = subprocess.run(
            cmd, shell=True, input=b'{"prompt":"sensitive test placeholder"}', capture_output=True, check=True
        )
        assert not result.stdout and not result.stderr and list(folder.iterdir()) == [folder / "face"]
        assert (folder / "face").read_text() == face
    for event, want in [
        ("turn.started", "think"),
        ("turn.completed", "ok"),
        ("turn.failed", "fault"),
        ("error", "fault"),
        ("turn.interrupted", "auto"),
    ]:
        companion.codex_stream(io.BytesIO(b"x" * 1100000 + b"\n" + json.dumps({"type": event}).encode()), folder)
        assert companion.state_now(folder) == want
    companion.write_state(folder, "ok")
    os.utime(folder / "face", (0, 0))
    assert companion.state_now(folder) == "auto"
    panel = companion.Displays(["node1"])
    with patch.object(companion, "choose") as choose:
        panel.show("think")
        panel.show("think")
        panel.at -= 41
        panel.show("think")
        panel.release()
        assert [x.args[1] for x in choose.call_args_list] == ["think", "think", "auto"]
    print("PASS hooks, bounded event streaming, TTL, keepalive and release")
    for chat in (False, True):
        with ThreadingHTTPServer(("127.0.0.1", 0), companion.handler(folder, panel, chat)) as server:
            threading.Thread(target=server.serve_forever, daemon=True).start()
            url = "127.0.0.1:" + str(server.server_port)

            def send(path, data, code, origin="http://" + url):
                conn = HTTPConnection(url, timeout=4)
                conn.request(
                    "POST" if data else "GET",
                    path,
                    json.dumps(data),
                    {"Content-Type": "application/json", "Origin": origin, "X-Glass-Studio": "1"},
                )
                res = conn.getresponse()
                body = res.read()
                conn.close()
                assert res.status == code, (path, res.status)
                return json.loads(body)

            assert send("/state", None, 200)["chat"] == chat
            send("/face", {"face": "field arm"}, 400)
            send("/face", {"face": "ok"}, 403, "https://example.org")
            send("/face", {"face": "listen"}, 200)
            assert send("/state", None, 200)["face"] == "listen"
            with patch.object(companion, "request_answer", return_value="本地测试") as fake:
                body = send("/chat", {"messages": ["一", "二", "三"]}, 200 if chat else 404)
                if chat:
                    assert body["text"] == "本地测试"
                    assert [m["role"] for m in fake.call_args.args[0]] == ["user", "assistant", "user"]
                    assert send("/state", None, 200)["face"] == "speak"
                else:
                    fake.assert_not_called()
            server.shutdown()
print("PASS loopback-only handlers, origin rejection, optional chat with mock provider")
