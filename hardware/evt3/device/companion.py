#!/usr/bin/env python3
"""Local Glass Studio bridge. No serial connections or model calls by default."""

import argparse
from contextlib import ExitStack
import http.server
import json
import os
from pathlib import Path
import shlex
import sys
import tempfile
import threading
import time
import urllib.request
import webbrowser

from console import FACES, identify, open_port, choose

HERE = Path(__file__).resolve().parent
HOOKS = {
    "UserPromptSubmit": "think",
    "PreToolUse": "think",
    "PermissionRequest": "listen",
    "PostToolUse": "think",
    "Stop": "ok",
}
# A bridge crash also expires the firmware's manual state within 120 seconds.
TTL = {"listen": 90, "think": 120, "speak": 60, "fault": 8, "ok": 6, "idle": 4, "sleep": 120}
LABELS = {"auto", "idle", *FACES}


def event_face(obj):
    if not isinstance(obj, dict):
        return None
    event = obj.get("type")
    if event in ("turn.started", "item.started", "item.updated"):
        return "think"
    if event == "item.completed":
        item = obj.get("item")
        return "speak" if isinstance(item, dict) and item.get("type") == "agent_message" else "think"
    if event == "turn.completed":
        return "ok"
    if event in ("turn.failed", "error"):
        return "fault"
    if event == "turn.interrupted":
        return "auto"
    return None


def write_state(folder, state):
    if state not in LABELS:
        raise ValueError("Invalid state")
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=folder, mode="w", delete=False) as f:
        f.write(state)
    os.replace(f.name, folder / "face")


def state_now(folder):
    try:
        with (folder / "face").open("rb") as f:
            label = f.read(10).decode("ascii")
            age = time.time() - os.fstat(f.fileno()).st_mtime
        if label in TTL and -1 <= age < TTL[label]:
            return label
    except (OSError, ValueError):
        pass
    return "auto"


def codex_stream(stream, folder, show_reply=False):
    # Consume one event at a time. Never copy transcripts to disk or serial.
    limit = 1024 * 1024
    while True:
        line = stream.readline(limit)
        if not line:
            return
        if len(line) == limit and not line.endswith(b"\n"):
            while line and not line.endswith(b"\n"):
                line = stream.readline(limit)
            continue
        try:
            event = json.loads(line)
            face = event_face(event)
        except (ValueError, RecursionError):
            continue
        if face:
            write_state(folder, face)
        if show_reply and face == "speak":
            text = event["item"].get("text")
            if isinstance(text, str):
                print(text, flush=True)


def hooks_config(folder):
    # Each command has a fixed argument. Prompt, paths, tool outputs etc. are ignored.
    prefix = shlex.join([sys.executable, str(Path(__file__).resolve()), "--folder", str(folder), "hook"])
    return {
        "hooks": {
            name: [{"hooks": [{"type": "command", "command": prefix + " " + face, "timeout": 3}]}]
            for name, face in HOOKS.items()
        }
    }


class Displays:
    def __init__(self, ports):
        self.outputs = ports
        self.report = "预览模式"
        self.last = None
        self.at = 0

    def show(self, state):
        if self.outputs and (state != self.last or state != "auto" and time.monotonic() - self.at >= 40):
            for port in self.outputs:
                choose(port, state)
            self.last = state
            self.at = time.monotonic()
            self.report = "已收到串口确认"

    def release(self):
        for port in self.outputs:
            try:
                choose(port, "auto")
            except Exception:
                pass


def request_answer(messages):
    data = json.dumps(
        {
            "model": os.getenv("RWC_CHAT_MODEL", "gpt-4.1-mini"),
            "input": messages,
            "instructions": "你是玻璃里的桌面助手。用用户的语言简短回答。没有硬件控制能力。",
            "tools": [],
            "store": False,
            "max_output_tokens": 350,
        }
    ).encode()
    req = urllib.request.Request(
        "https://api.openai.com/v1/responses",
        data,
        {"Authorization": "Bearer " + os.environ["OPENAI_API_KEY"], "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=35) as r:
        answer = json.loads(r.read(512 * 1024))
    text = "\n".join(
        part["text"]
        for item in answer["output"]
        if item.get("type") == "message"
        for part in item.get("content", [])
        if part.get("type") == "output_text"
    )
    if not text:
        raise ValueError("No answer")
    return text[:2000]


def handler(folder, display, chat):
    chat_lock = threading.Lock()

    class Studio(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def send_data(self, status, body):
            if isinstance(body, bytes):
                mime = "text/html"
            else:
                body = json.dumps(body, ensure_ascii=False).encode()
                mime = "application/json"
            self.send_response(status)
            self.send_header("Content-Type", mime + "; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def local(self):
            host = f"127.0.0.1:{self.server.server_port}"
            return self.headers.get("Host") == host and (
                self.command == "GET"
                or self.headers.get("Origin") == "http://" + host
                and self.headers.get_content_type() == "application/json"
                and self.headers.get("X-Glass-Studio") == "1"
            )

        def do_GET(self):
            if not self.local():
                return self.send_data(403, {})
            if self.path == "/":
                return self.send_data(200, (HERE / "studio/Glass-Studio.html").read_bytes())
            if self.path == "/state":
                return self.send_data(200, {"face": state_now(folder), "port": display.report, "chat": chat})
            self.send_data(404, {})

        def do_POST(self):
            if not self.local():
                return self.send_data(403, {})
            try:
                n = int(self.headers.get("Content-Length", 0))
                if not 0 < n <= 20000:
                    raise ValueError()
                fields = json.loads(self.rfile.read(n))
                if not isinstance(fields, dict):
                    raise ValueError()
            except (ValueError, RecursionError):
                return self.send_data(400, {})
            if self.path == "/face":
                f = fields.get("face")
                if not isinstance(f, str) or f not in LABELS:
                    return self.send_data(400, {})
                write_state(folder, f)
                return self.send_data(200, {"face": f})
            if self.path != "/chat" or not chat:
                return self.send_data(404, {})
            history = fields.get("messages")
            if (
                not isinstance(history, list)
                or not 1 <= len(history) <= 7
                or len(history) % 2 == 0
                or not all(isinstance(v, str) and 0 < len(v) <= 2000 for v in history)
            ):
                return self.send_data(400, {})
            if not chat_lock.acquire(False):
                return self.send_data(409, {})
            try:
                write_state(folder, "think")
                messages = [{"role": ("user", "assistant")[i % 2], "content": v} for i, v in enumerate(history)]
                answer = request_answer(messages)
            except Exception:
                write_state(folder, "fault")
                return self.send_data(502, {"error": "对话请求失败，请检查网络、模型与 API 配置。"})
            finally:
                chat_lock.release()
            write_state(folder, "speak")
            self.send_data(200, {"text": answer})

    return Studio


def run(args):
    if args.node and (args.nova or args.prism):
        raise ValueError("Select Node-1 or directly attached displays")
    if args.chat and not os.getenv("OPENAI_API_KEY"):
        raise ValueError("Set OPENAI_API_KEY before opting into paid chat")
    with ExitStack() as stack:
        outputs = []
        for name, path in [("node1", args.node), ("nova", args.nova), ("prism", args.prism)]:
            if not path:
                continue
            port = stack.enter_context(open_port(path))
            status = identify(port, name)
            if name == "node1" and not status.get("display_ap"):
                raise RuntimeError("Check Node-1 pairing")
            if status.get("test") or status.get("pending_restart"):
                raise RuntimeError("Exit calibration or restart first")
            outputs.append(port)
        panel = Displays(outputs)
        server = stack.enter_context(
            http.server.ThreadingHTTPServer(("127.0.0.1", args.port), handler(args.folder, panel, args.chat))
        )
        url = f"http://127.0.0.1:{server.server_port}/"
        print(url, flush=True)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        if args.open:
            webbrowser.open(url)
        try:
            while True:
                panel.show(state_now(args.folder))
                time.sleep(0.12)
        except KeyboardInterrupt:
            pass
        finally:
            panel.release()
            server.shutdown()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--folder", type=Path, default=Path.home() / ".rwc-glass")
    sub = p.add_subparsers(dest="what", required=True)
    sub.add_parser("hooks", help="Print a project hooks.json without changing Codex settings")
    sub.add_parser("events", help="Consume codex exec --json on stdin").add_argument(
        "--show-reply", action="store_true", help="Also print final agent replies to this terminal"
    )
    sub.add_parser("hook").add_argument("state", choices=sorted(LABELS))
    r = sub.add_parser("run")
    for name in ("node", "nova", "prism"):
        r.add_argument("--" + name, metavar="PORT")
    r.add_argument("--port", type=int, default=8765)
    r.add_argument("--open", action="store_true")
    r.add_argument("--chat", action="store_true", help="Opt in to billable OpenAI chat requests on explicit send")
    a = p.parse_args()
    a.folder = a.folder.expanduser().resolve()
    if a.what == "hooks":
        print(json.dumps(hooks_config(a.folder), ensure_ascii=False, indent=2))
    elif a.what == "events":
        codex_stream(sys.stdin.buffer, a.folder, a.show_reply)
    elif a.what == "hook":
        # Drain without inspecting the hook payload, including very large tool results.
        while sys.stdin.buffer.read(65536):
            pass
        try:
            write_state(a.folder, a.state)
        except OSError:
            pass  # Hardware issues must never block Codex
    else:
        run(a)


if __name__ == "__main__":
    main()
