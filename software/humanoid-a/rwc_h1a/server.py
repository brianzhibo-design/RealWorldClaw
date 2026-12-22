"""局域网接口（HTTPS + JSON），在树莓派上跑（RWC-H1A-API-001）。只用标准库。

所有接口都要 Authorization: Bearer <令牌>，除了 GET /v1/info 和 POST /v1/pair。
接口说明见 RWC-H1A-API-001 第 2 节；配对和证书见 RWC-H1A-NET-001 第 4 节。
"""
from __future__ import annotations

import asyncio
import base64
import concurrent.futures
import hashlib
import json
import logging
import ssl
import threading
import time
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, urlparse

from .auth import Auth, AuthError
from .core_client import LinkDown
from .face import FACE_TYPES
from .proto import frame as F
from .robot import LINK_HINT, ROLES, Robot, ToolError

log = logging.getLogger("rwc.api")
API_VERSION = "rwc-h1a/1"
MAX_BODY = 64 * 1024
HANDSHAKE_TIMEOUT = 5.0
REQUEST_TIMEOUT = 30.0
MAX_WORKERS = 64
MAX_SSE = 16
SSE_HEARTBEAT = 15.0
AUTH_AUDIT_WINDOW = 60.0
PAIR_RATE_MAX = 5
PAIR_RATE_WINDOW = 60.0
PAIR_FAIL_DELAY = 0.5


class _BodyError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


class _Server(ThreadingHTTPServer):
    """TLS 握手放进工作线程并设超时，并发线程数设上限，避免单条静默连接卡死 accept 线程。"""
    daemon_threads = True
    block_on_close = False
    request_queue_size = MAX_WORKERS

    def __init__(self, addr, handler, handshake_timeout=HANDSHAKE_TIMEOUT, request_timeout=REQUEST_TIMEOUT,
                 max_workers=MAX_WORKERS):
        self.handshake_timeout = handshake_timeout
        self.request_timeout = request_timeout
        self._slots = threading.BoundedSemaphore(max_workers)
        super().__init__(addr, handler)

    def process_request(self, request, client_address):
        if not self._slots.acquire(blocking=False):
            log.warning("并发连接数已达上限，关闭来自 %s 的连接", client_address[0])
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self._slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            if isinstance(request, ssl.SSLSocket):
                request.settimeout(self.handshake_timeout)
                request.do_handshake()
            request.settimeout(self.request_timeout)
            self.finish_request(request, client_address)
        except (ssl.SSLError, TimeoutError, OSError) as e:
            log.debug("连接 %s 握手或读写失败：%s", client_address[0], e)
        except Exception:                           # noqa: BLE001
            self.handle_error(request, client_address)
        finally:
            try:
                self.shutdown_request(request)
            finally:
                self._slots.release()


def cert_fingerprint(certfile):
    with open(certfile, encoding="ascii") as f:
        der = ssl.PEM_cert_to_DER_cert(f.read())
    return ":".join(f"{b:02X}" for b in hashlib.sha256(der).digest())


def _jsonable(o):
    if isinstance(o, (bytes, bytearray)):
        return o.hex()
    return str(o)


class ApiServer:
    def __init__(self, robot: Robot, auth: Auth, loop, host="0.0.0.0", port=8443, certfile=None, keyfile=None,
                 allow_http_localhost=False, handshake_timeout=HANDSHAKE_TIMEOUT, request_timeout=REQUEST_TIMEOUT,
                 max_workers=MAX_WORKERS, pair_rate_max=PAIR_RATE_MAX, pair_rate_window=PAIR_RATE_WINDOW,
                 pair_fail_delay=PAIR_FAIL_DELAY, max_sse=MAX_SSE, sse_heartbeat=SSE_HEARTBEAT):
        self.robot, self.auth, self.loop = robot, auth, loop
        self._rate_lock = threading.Lock()
        self._sse_slots = threading.BoundedSemaphore(max_sse)
        self.sse_heartbeat = sse_heartbeat
        self._authfail = {}                 # 来源地址 → 上次记审计的时间（令牌错/配对失败 60 s 只记一条，防刷爆日志）
        self._pairfail_audit = {}
        self._pair_fails = {}               # 来源地址 → 窗口内失败/进行中配对尝试的时间戳队列
        self._pair_inflight = set()         # 当前正在处理 /v1/pair 的来源地址（防并发关停配对窗）
        self.pair_rate_max = pair_rate_max
        self.pair_rate_window = pair_rate_window
        self.pair_fail_delay = pair_fail_delay
        self.fingerprint = cert_fingerprint(certfile) if certfile else None
        if not certfile and not (allow_http_localhost and host in ("127.0.0.1", "::1")):
            raise ValueError("没有证书时只能绑定 127.0.0.1（开发用）")
        handler = type("H", (Handler,), {"api": self})
        self.httpd = _Server((host, port), handler, handshake_timeout=handshake_timeout,
                             request_timeout=request_timeout, max_workers=max_workers)
        if certfile:
            ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            ctx.minimum_version = ssl.TLSVersion.TLSv1_2
            ctx.load_cert_chain(certfile, keyfile)
            self.httpd.socket = ctx.wrap_socket(self.httpd.socket, server_side=True, do_handshake_on_connect=False)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, name="rwc-api", daemon=True)

    def start(self):
        self.thread.start()
        return self

    def stop(self):
        self.httpd.shutdown()
        self.httpd.server_close()

    def run(self, coro, timeout=60.0):
        fut = asyncio.run_coroutine_threadsafe(coro, self.loop)
        try:
            return fut.result(timeout)
        except concurrent.futures.TimeoutError:
            fut.cancel()                    # 不再等它；动作本身由核心板的期限兜底
            raise

    def should_audit(self, bucket, ip, window=AUTH_AUDIT_WINDOW):
        """同一来源地址在 window 秒内只记一次审计，防 401 或失败 /v1/pair 刷爆 audit.jsonl。"""
        now = time.monotonic()
        with self._rate_lock:
            if len(bucket) > 1024:
                for k in [k for k, t in bucket.items() if now - t > window]:
                    del bucket[k]
            if now - bucket.get(ip, -1e9) > window:
                bucket[ip] = now
                return True
            return False

    def pair_acquire(self, ip):
        """按来源 IP 限流 /v1/pair：同 IP 最多 1 个并发，窗口内最多 pair_rate_max 次失败尝试。返回 (允许, Retry-After)。"""
        now = time.monotonic()
        with self._rate_lock:
            if ip in self._pair_inflight:
                return False, 1
            if len(self._pair_fails) > 1024:
                for k in [k for k, dq in self._pair_fails.items() if not dq or now - dq[-1] >= self.pair_rate_window]:
                    del self._pair_fails[k]
            dq = self._pair_fails.setdefault(ip, deque())
            while dq and now - dq[0] >= self.pair_rate_window:
                dq.popleft()
            if len(dq) >= self.pair_rate_max:
                return False, max(1, int(self.pair_rate_window - (now - dq[0]) + 0.999))
            dq.append(now)
            self._pair_inflight.add(ip)
            return True, 0

    def pair_release(self, ip, refund=False):
        with self._rate_lock:
            self._pair_inflight.discard(ip)
            if refund:
                dq = self._pair_fails.get(ip)
                if dq:
                    dq.pop()
                    if not dq:
                        self._pair_fails.pop(ip, None)


def _int_arg(q, name, default, lo, hi=None):
    """查询参数里的整数；不是整数或越界返回 None。"""
    raw = (q.get(name) or [str(default)])[0]
    try:
        v = int(raw)
    except ValueError:
        return None
    if v < lo or (hi is not None and v > hi):
        return None
    return v


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "rwc-robotd"
    sys_version = ""
    api: ApiServer = None

    def log_message(self, fmt, *args):
        log.debug("%s %s", self.address_string(), fmt % args)

    # ------------------------------------------------------------ 小工具
    def _send(self, code, obj=None, raw=None, ctype="application/json", headers=None):
        body = raw if raw is not None else json.dumps(obj, ensure_ascii=False, default=_jsonable).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype + ("; charset=utf-8" if ctype == "application/json" else ""))
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        if self.close_connection and "Connection" not in (headers or {}):
            self.send_header("Connection", "close")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _err(self, code, ecode, message, hint="", headers=None):
        self._send(code, {"ok": False, "code": ecode, "message": message, "hint": hint}, headers=headers)

    def _body(self):
        vals = self.headers.get_all("Content-Length") or []
        if len(vals) > 1:
            raise _BodyError(400, "重复的 Content-Length")
        raw_len = vals[0].strip() if vals else ""
        if not raw_len:
            n = 0
        else:
            if not raw_len.isascii() or not raw_len.isdigit():
                raise _BodyError(400, "Content-Length 必须是非负整数")
            n = int(raw_len)
        if n > MAX_BODY:
            raise _BodyError(413, "请求体太大")
        if not n:
            return {}
        raw = self.rfile.read(n)
        if len(raw) < n:
            raise _BodyError(400, "请求体不完整")
        obj = json.loads(raw)
        if not isinstance(obj, dict):
            raise _BodyError(400, "请求体要是 JSON 对象")
        return obj

    def _read_body(self):
        try:
            return self._body()
        except _BodyError as e:
            self.close_connection = True
            self._err(e.status, "E_PAYLOAD", str(e))
            return None
        except (ValueError, json.JSONDecodeError) as e:
            self.close_connection = True
            self._err(400, "E_PAYLOAD", str(e))
            return None

    def _bearer(self):
        h = self.headers.get("Authorization", "")
        return h[7:].strip() if h.startswith("Bearer ") else None

    def _who(self, need):
        who = self.api.auth.check(self._bearer())
        if who is None:
            ip = self.client_address[0]
            if self.api.should_audit(self.api._authfail, ip):
                self.api.robot.audit.write(who="?", role="-", tool="auth", args={"from": ip, "path": self.path[:60]},
                                           ok=False, code="E_AUTH")
            if self.headers.get("Content-Length") is not None:
                self.close_connection = True
            self._err(401, "E_AUTH", "没有令牌或令牌无效", "先配对：rwc pair <机器人地址>")
            return None
        if ROLES[who["role"]] < ROLES[need]:
            if self.headers.get("Content-Length") is not None:
                self.close_connection = True
            self._err(403, "E_PERMISSION", f"{who['role']} 角色不能做这件事（要 {need}）")
            return None
        return who

    # ------------------------------------------------------------ 路由
    def do_GET(self):
        u = urlparse(self.path)
        p, q = u.path, parse_qs(u.query)
        try:
            if p == "/v1/info":
                r = self.api.robot
                return self._send(200, {"name": r.name, "api": API_VERSION, "model": "RWC-H1A", "simulated": r.sim,
                                        "fingerprint": self.api.fingerprint, "pairing_open": self.api.auth.pairing_open(),
                                        "boot": r.boot_id})
            if p == "/v1/status":
                who = self._who("observer")
                return who and self._send(200, self.api.run(self.api.robot.call("robot_status", {}, who)))
            if p == "/v1/modules":
                who = self._who("observer")
                return who and self._send(200, self.api.run(self.api.robot.call("list_modules", {}, who)))
            if p == "/v1/tools":
                who = self._who("observer")
                return who and self._send(200, {"tools": self.api.robot.tool_specs(who["role"]),
                                                "version": self.api.robot.tools_version})
            if p.startswith("/v1/camera/"):
                who = self._who("agent")
                if not who:
                    return
                name = p.rsplit("/", 1)[1]
                cam, _, ext = name.partition(".")
                if ext not in ("", "jpg", "jpeg", "png"):
                    return self._err(404, "E_NOT_FOUND", "图片地址形如 /v1/camera/head.jpg（真摄像头给 JPEG，模拟器给 PNG）")
                r = self.api.run(self.api.robot.call("camera_snapshot", {"camera": cam}, who))
                extra = {"X-RWC-Note": quote(r["note"])} if r.get("note") else {}   # 头里只能放 ASCII：中文按 URL 编码
                return self._send(200, raw=r["image"], ctype=r["mime"], headers=extra)
            if p == "/v1/events":
                who = self._who("observer")
                if not who:
                    return
                since = _int_arg(q, "since", 0, 0)
                if since is None:
                    return self._err(400, "E_PAYLOAD", "since 要是不小于 0 的整数")
                return self._sse(since, self._bearer())
            if p == "/v1/audit":
                who = self._who("operator")
                if not who:
                    return
                n = _int_arg(q, "n", 100, 1, 1000)
                if n is None:
                    return self._err(400, "E_PAYLOAD", "n 要是 1–1000 的整数")
                return self._send(200, {"audit": self.api.robot.audit.tail(n)})
            if p == "/v1/tokens":
                who = self._who("operator")
                return who and self._send(200, {"tokens": self.api.auth.list()})
            return self._err(404, "E_NOT_FOUND", f"没有 {p}")
        except ToolError as e:
            return self._send(422, e.as_dict())
        except Exception:                                # noqa: BLE001
            log.exception("GET %s", p)
            return self._err(500, "E_INTERNAL", "服务器内部错误", "请查看机器人服务端日志。")

    def do_POST(self):
        p = urlparse(self.path).path
        try:
            if p == "/v1/pair":
                body = self._read_body()
                if body is None:
                    return
                return self._pair(body)
            if p == "/v1/stop":
                who = self._who("observer")
                if not who or self._read_body() is None:
                    return
                return self._send(200, self.api.run(self.api.robot.call("stop_all", {}, who), timeout=5))
            if p.startswith("/v1/tools/"):
                name = p[len("/v1/tools/"):]
                who = self._who("observer")
                if not who:
                    return
                body = self._read_body()
                if body is None:
                    return
                args = body.get("args", {})
                if not isinstance(args, dict):
                    return self._err(400, "E_PAYLOAD", "args 要是对象")
                try:
                    res = self.api.run(self.api.robot.call(name, args, who), timeout=120)
                except concurrent.futures.TimeoutError:
                    return self._err(504, "E_TIMEOUT", f"{name} 120 秒没做完，已不再等",
                                     "动作可能还在进行：先 robot_status 看一眼，必要时 stop_all。")
                if "image" in res:
                    res = dict(res)
                    res["image_base64"] = base64.b64encode(res.pop("image")).decode("ascii")
                return self._send(200, res)
            if p in ("/v1/resume", "/v1/bench"):
                who = self._who("operator")
                body = self._read_body() if who else None
                if body is None:
                    return
                tool, args = p[len("/v1/"):], {}
                if tool == "bench":
                    s = body.get("seconds", 120)
                    if isinstance(s, bool) or not isinstance(s, (int, float)) or not 0 <= s <= 600:
                        return self._err(400, "E_PAYLOAD", "seconds 要在 0–600 之间，0 = 关掉检修模式")
                    args = {"seconds": s}
                try:
                    res = self.api.run(self.api.robot.bench(s) if tool == "bench" else self.api.robot.resume(), timeout=15)
                except Exception as e:                   # noqa: BLE001
                    timed_out = isinstance(e, (asyncio.TimeoutError, concurrent.futures.TimeoutError))
                    name = ("E_LINK" if isinstance(e, LinkDown) else "E_TIMEOUT" if timed_out
                            else F.ERR_NAMES.get(getattr(e, "code", None), "E_CORE"))
                    self.api.robot.audit.write(who=who["name"], role=who["role"], tool=tool, args=args, ok=False, code=name)
                    hint = {"E_CONFIRM": "要人在机器人跟前，10 秒内按一下背部确认键。", "E_LINK": LINK_HINT}.get(
                        name, "急停还按着、电量太低时不能恢复；先到现场处理。" if tool == "resume" else "底盘口要有就绪的模块。")
                    return self._err(409, name, f"{'没有恢复' if tool == 'resume' else '没有进入检修模式'}：{e}", hint)
                self.api.robot.audit.write(who=who["name"], role=who["role"], tool=tool, args=args, ok=True)
                return self._send(200, {"ok": True, "result": res})
            if p == "/v1/fingertip_kit":
                who = self._who("operator")
                if not who:
                    return
                body = self._read_body()
                if body is None:
                    return
                hand, kit = body.get("hand"), body.get("kit")
                if hand not in ("left", "right") or kit not in ("hard", "finray"):
                    return self._err(400, "E_PAYLOAD", "hand 只能是 left / right，kit 只能是 hard / finray")
                try:
                    res = self.api.run(self.api.robot.set_fingertip_kit(hand, kit), timeout=10)
                except ToolError as e:
                    self.api.robot.audit.write(who=who["name"], role=who["role"], tool="fingertip_kit",
                                               args={"hand": hand, "kit": kit}, ok=False, code=e.code)
                    raise
                self.api.robot.audit.write(who=who["name"], role=who["role"], tool="fingertip_kit", args={"hand": hand, "kit": kit}, ok=True)
                return self._send(200, dict({"ok": True}, **res))
            if p == "/v1/face_type":
                who = self._who("operator")
                if not who:
                    return
                body = self._read_body()
                if body is None:
                    return
                ft = body.get("face")
                if ft not in FACE_TYPES:
                    return self._err(400, "E_PAYLOAD", f"face 只能是 {list(FACE_TYPES)}")
                try:
                    res = self.api.robot.set_face_type(ft)
                except ToolError as e:
                    self.api.robot.audit.write(who=who["name"], role=who["role"], tool="face_type",
                                               args={"face": ft}, ok=False, code=e.code)
                    return self._send(503, dict(e.as_dict(), persisted=False))
                self.api.robot.audit.write(who=who["name"], role=who["role"], tool="face_type", args={"face": ft}, ok=True)
                return self._send(200, dict({"ok": True}, **res))
            self.close_connection = True
            return self._err(404, "E_NOT_FOUND", f"没有 {p}")
        except ToolError as e:
            return self._send(422, e.as_dict())
        except Exception as e:                           # noqa: BLE001
            log.exception("POST %s", p)
            if getattr(e, "code", None) is not None:
                return self._err(422, "E_CORE", str(e))
            return self._err(500, "E_INTERNAL", "服务器内部错误", "请查看机器人服务端日志。")

    def do_DELETE(self):
        p = urlparse(self.path).path
        if p.startswith("/v1/tokens/"):
            who = self._who("operator")
            if not who:
                return
            tid = p.rsplit("/", 1)[1]
            ok = self.api.auth.revoke(tid)
            if ok:
                with self.api.robot.cond:
                    self.api.robot.cond.notify_all()
            self.api.robot.audit.write(who=who["name"], role=who["role"], tool="revoke", args={"id": tid[:16]}, ok=ok)
            return self._send(200 if ok else 404, {"ok": ok})
        return self._err(404, "E_NOT_FOUND", f"没有 {p}")

    def _pair(self, body):
        """配对：按 IP 限流 → 核对配对码 →（要 operator 时）请现场的人短按确认键 → 发令牌。失败审计按 IP 60 s 合并，配对码不记。"""
        name, role = body.get("name", ""), body.get("role", "agent")
        audit = self.api.robot.audit
        ip = self.client_address[0]
        src = {"from": ip}
        ok_rate, retry_after = self.api.pair_acquire(ip)
        if not ok_rate:
            if self.api.should_audit(self.api._pairfail_audit, ip):
                audit.write(who=str(name)[:40], role=str(role)[:10], tool="pair", args=src, ok=False, code="E_RATE")
            self.close_connection = True
            return self._err(429, "E_RATE", "配对请求太频繁，请稍后再试",
                             "等冷却结束再试；确认机器人背部配对窗口已打开。",
                             headers={"Retry-After": str(retry_after)})
        released = False
        guard = None

        def unlock_confirm():
            nonlocal guard
            if guard is not None:
                g, guard = guard, None
                g.__exit__(None, None, None)

        def finish(do_refund=False):
            nonlocal released
            unlock_confirm()
            if not released:
                released = True
                self.api.pair_release(ip, refund=do_refund)

        try:
            if role == "operator" and self.api.auth.pairing_open():
                guard = self.api.robot.confirm_guard()
                guard.__enter__()
            try:
                self.api.auth.claim(body.get("code", ""), name, role)
            except AuthError as e:
                unlock_confirm()
                if self.api.should_audit(self.api._pairfail_audit, ip):
                    audit.write(who=str(name)[:40], role=str(role)[:10], tool="pair", args=src, ok=False, code=e.code)
                time.sleep(self.api.pair_fail_delay)          # 拖慢猜码（期间仍占用同 IP 并发槽）
                finish(False)
                return self._err(403 if e.code != "E_PAYLOAD" else 400, e.code, e.message)
            if role == "operator":
                if guard is None:
                    guard = self.api.robot.confirm_guard()
                    guard.__enter__()
                try:
                    self.api.run(self.api.robot.physical_confirm(f"「{name[:10]}」要当操作员？是就短按确认键"), timeout=15)
                except Exception as e:                       # noqa: BLE001 没按（E_CONFIRM）或链路问题：都不发操作员令牌
                    down = isinstance(e, LinkDown)
                    audit.write(who=name, role=role, tool="pair", args=src, ok=False, code="E_LINK" if down else "E_CONFIRM")
                    self.api.robot.face.end_pairing()
                    finish(True)
                    if down:
                        return self._err(503, "E_LINK", "核心板断线，收不到确认键，没有发操作员令牌", LINK_HINT)
                    return self._err(403, "E_CONFIRM", "10 秒内没有按背部确认键，没有发操作员令牌",
                                     "操作员令牌要人在机器人跟前确认：重新长按确认键开窗口，输完配对码后再短按一下。")
            token, rec = self.api.auth.issue(name, role)
            audit.write(who=name, role=role, tool="pair", args=dict(src, id=rec["id"]), ok=True)
            self.api.robot.face.end_pairing()
            self.api.robot.face.text("配对成功：" + rec["name"][:16], 5)
            self.api.robot._push_event({"event": "paired", "source": "robot", "severity": "info",
                                        "data": {"name": rec["name"], "role": rec["role"], "id": rec["id"]}})
            finish(True)
            return self._send(200, {"ok": True, "token": token, "id": rec["id"], "role": rec["role"],
                                    "fingerprint": self.api.fingerprint})
        finally:
            finish(False)

    def _sse(self, since, token):
        if not self.api._sse_slots.acquire(blocking=False):
            self.close_connection = True
            return self._err(503, "E_BUSY", "实时事件流连接数已达上限，请稍后再试",
                             "关闭不再使用的事件流连接后再重连；急停与普通工具调用不受影响。")
        try:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = True
            last = since if since <= self.api.robot.ev_seq else 0     # 客户端的号比这里还大：机器人重启过，从头给
            while True:
                evs = self.api.robot.events_since(last, timeout=self.api.sse_heartbeat)
                if not self.api.auth.check(token):
                    return
                if not evs:
                    self.wfile.write(b": keepalive\n\n")
                else:
                    for e in evs:
                        if not self.api.auth.check(token):
                            return
                        last = e["id"]
                        data = json.dumps(e, ensure_ascii=False, default=_jsonable)
                        self.wfile.write(f"id: {e['id']}\nevent: {e.get('event', 'event')}\ndata: {data}\n\n".encode("utf-8"))
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, ssl.SSLError, OSError):
            return
        finally:
            self.api._sse_slots.release()
