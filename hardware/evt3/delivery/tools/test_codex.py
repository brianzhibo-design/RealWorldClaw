"""Offline Codex integration. POSIX, codex CLI and pyserial, no API key or physical board."""

import json
import os
from pathlib import Path
import pty
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading
import time
import tty
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.request import urlopen

BRIDGE = Path(__file__).resolve().parents[2] / "device/companion.py"


class ResponseFixture(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length", "0")))
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Connection", "close")
        self.end_headers()
        item = dict(
            type="message", role="assistant", id="msg_local", content=[dict(type="output_text", text="Offline fixture")]
        )
        for event in [
            dict(type="response.created", response={"id": "resp_local"}),
            dict(type="response.output_item.done", item=item, output_index=0),
            dict(type="response.completed", response={"id": "resp_local", "status": "completed", "output": [item]}),
        ]:
            self.wfile.write(("event: " + event["type"] + "\ndata: " + json.dumps(event) + "\n\n").encode())
            self.wfile.flush()
            time.sleep(0.3)


def serial_double(fd, lines):
    data = b""
    while True:
        try:
            data += os.read(fd, 128)
        except OSError:
            return
        while b"\n" in data:
            command, data = data.split(b"\n", 1)
            lines.append(command)
            if command == b"status":
                reply = {"board": "node1", "display_ap": 1}
            elif command.startswith(b"face "):
                reply = {"ok": True}
            else:
                reply = {"error": True}
            os.write(fd, json.dumps(reply).encode() + b"\r\n")


def check():
    with TemporaryDirectory() as d, HTTPServer(("127.0.0.1", 0), ResponseFixture) as api:
        home = Path(d)
        # Do not inherit a model credential or load user hooks.
        env = {
            "CODEX_HOME": d,
            "HOME": d,
            "PATH": os.environ["PATH"],
            "LANG": "en_US.UTF-8",
            "TERM": "dumb",
            "NO_COLOR": "1",
        }
        (home / "config.toml").write_text(f"""model_provider = "fixture"
model = "gpt-5"
[model_providers.fixture]
name = "local response fixture"
base_url = "http://127.0.0.1:{api.server_port}/v1"
wire_api = "responses"
requires_openai_auth = false
""")
        threading.Thread(target=api.serve_forever, daemon=True).start()
        master, slave = pty.openpty()
        tty.setraw(slave)
        lines = []
        thread = threading.Thread(target=serial_double, args=(master, lines), daemon=True)
        thread.start()
        cmd = [sys.executable, str(BRIDGE), "--folder", str(home / "events")]
        bridge = subprocess.Popen(cmd + ["run", "--port", "0", "--node", os.ttyname(slave)], stdout=subprocess.PIPE)
        try:
            base = bridge.stdout.readline().decode().strip()
            assert base.startswith("http://127.0.0.1:")
            with subprocess.Popen(
                [
                    "codex",
                    "exec",
                    "--ephemeral",
                    "--json",
                    "--skip-git-repo-check",
                    "--sandbox",
                    "read-only",
                    "offline integration fixture",
                ],
                cwd=d,
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
            ) as cli:
                try:
                    with subprocess.Popen(
                        cmd + ["events", "--show-reply"], stdin=cli.stdout, stdout=subprocess.PIPE
                    ) as consumer:
                        try:
                            reply = consumer.communicate(timeout=25)[0]
                        finally:
                            if consumer.poll() is None:
                                consumer.kill()
                        assert consumer.returncode == 0 and b"Offline fixture" in reply
                    assert cli.wait(timeout=4) == 0
                finally:
                    if cli.poll() is None:
                        cli.kill()
            time.sleep(0.4)
            with urlopen(base + "state", timeout=3) as res:
                state = json.load(res)
            assert state["face"] == "ok" and "串口" in state["port"]
        finally:
            if bridge.poll() is None:
                bridge.send_signal(signal.SIGINT)
                try:
                    bridge.wait(timeout=6)
                except subprocess.TimeoutExpired:
                    bridge.kill()
                    bridge.wait()
            api.shutdown()
            os.close(slave)
            thread.join(1)
            os.close(master)
        assert b"face think" in lines and b"face ok" in lines and lines[-1] == b"face auto"
        assert all(v in (b"status", b"face auto", b"face think", b"face speak", b"face ok") for v in lines)
        print("PASS offline Codex CLI -> bridge -> PTY with simulated Node-1:", lines)


if __name__ == "__main__":
    check()
