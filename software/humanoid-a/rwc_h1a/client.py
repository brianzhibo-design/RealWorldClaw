"""电脑一侧连机器人的客户端（命令行和 MCP 桥都用它）。只用标准库。

证书：机器人用自签证书。第一次配对时记下证书指纹，并请人和机器人面部屏幕上显示的指纹前 16 位对一下；
之后每次连接都核对指纹（证书钉扎），对不上就拒绝连接——防止同一局域网里有人冒充机器人。
"""
from __future__ import annotations

import hashlib
import http.client
import json
import os
import ssl
from urllib.parse import urlparse

CONFIG = os.path.expanduser(os.environ.get("RWC_CONFIG", "~/.config/rwc/robots.json"))


class ApiError(Exception):
    def __init__(self, status, body):
        self.status = status
        self.body = body if isinstance(body, dict) else {"message": str(body)}
        super().__init__(f"{status} {self.body.get('code', '')} {self.body.get('message', '')}".strip())


class PinError(Exception):
    pass


def fp_of(der: bytes) -> str:
    return ":".join(f"{b:02X}" for b in hashlib.sha256(der).digest())


class RobotAPI:
    def __init__(self, url, token=None, fingerprint=None, timeout=130.0, insecure_no_pin=False):
        u = urlparse(url)
        self.https = u.scheme == "https"
        self.host = u.hostname
        self.port = u.port or (8443 if self.https else 80)
        self.token = token
        self.fingerprint = (fingerprint or "").strip() or None
        self.timeout = timeout
        self.insecure_no_pin = bool(insecure_no_pin)
        self.seen_fingerprint = None

    def _conn(self, timeout=None):
        to = timeout or self.timeout
        if not self.https:
            if self.host not in ("127.0.0.1", "localhost", "::1"):
                raise PinError("只有本机开发时才允许不加密的 http")
            return http.client.HTTPConnection(self.host, self.port, timeout=to)
        if not self.fingerprint and not self.insecure_no_pin:
            raise PinError("HTTPS 连接必须提供证书指纹（fingerprint）；若明确跳过校验，请显式启用 insecure_no_pin（不安全）。")
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE            # 不走 CA；下面自己核对指纹（已校验必须有指纹或显式 insecure_no_pin）
        c = http.client.HTTPSConnection(self.host, self.port, context=ctx, timeout=to)
        c.connect()
        self.seen_fingerprint = fp_of(c.sock.getpeercert(binary_form=True))
        if self.fingerprint and self.seen_fingerprint != self.fingerprint.upper():
            c.close()
            raise PinError(f"证书指纹对不上：记录的是 {self.fingerprint[:23]}…，现在是 {self.seen_fingerprint[:23]}…。"
                           "机器人重装过就重新配对；没重装过就可能有人冒充，先别连。")
        return c

    def request(self, method, path, body=None, timeout=None, raw=False):
        c = self._conn(timeout)
        try:
            headers = {"Accept": "application/json"}
            if self.token:
                headers["Authorization"] = "Bearer " + self.token
            data = None
            if body is not None:
                data = json.dumps(body, ensure_ascii=False).encode("utf-8")
                headers["Content-Type"] = "application/json"
            c.request(method, path, body=data, headers=headers)
            r = c.getresponse()
            payload = r.read()
            if raw and r.status == 200:
                return payload, r.getheader("Content-Type")
            try:
                obj = json.loads(payload or b"{}")
            except json.JSONDecodeError:
                obj = {"message": payload[:200].decode("utf-8", "replace")}
            if r.status != 200:
                raise ApiError(r.status, obj)
            return obj
        finally:
            c.close()

    def events(self, since=0):
        """逐条产出 SSE 事件（dict）。连接断了就结束，调用方自己重连。"""
        c = self._conn(timeout=60)
        headers = {"Accept": "text/event-stream", "Authorization": "Bearer " + (self.token or "")}
        c.request("GET", f"/v1/events?since={since}", headers=headers)
        r = c.getresponse()
        if r.status != 200:
            raise ApiError(r.status, r.read()[:200].decode("utf-8", "replace"))
        data = []
        while True:
            line = r.fp.readline()
            if not line:
                return
            line = line.decode("utf-8").rstrip("\n")
            if line.startswith("data: "):
                data.append(line[6:])
            elif line == "" and data:
                yield json.loads("\n".join(data))
                data = []

    # 常用
    def info(self):
        return self.request("GET", "/v1/info", timeout=10)

    def status(self):
        return self.request("GET", "/v1/status")

    def tools(self):
        return self.request("GET", "/v1/tools", timeout=10)

    def call(self, name, args=None):
        return self.request("POST", f"/v1/tools/{name}", {"args": args or {}},
                            timeout=5 if name == "stop_all" else None)

    def bench(self, seconds):
        """检修模式（operator）：打开要人在机器人跟前 10 秒内按一下背部确认键；0 = 关掉。"""
        return self.request("POST", "/v1/bench", {"seconds": seconds}, timeout=20)

    def stop(self):
        return self.request("POST", "/v1/stop", {}, timeout=5)


# ------------------------------------------------------------------ 本机配置（令牌只存在这里，文件权限 600）
def load_config():
    if not os.path.exists(CONFIG):
        return {"default": None, "robots": {}}
    with open(CONFIG, encoding="utf-8") as f:
        return json.load(f)


def save_config(cfg):
    os.makedirs(os.path.dirname(CONFIG), mode=0o700, exist_ok=True)
    tmp = CONFIG + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=1)
    os.replace(tmp, CONFIG)


def api_for(name=None):
    cfg = load_config()
    name = name or os.environ.get("RWC_ROBOT") or cfg.get("default")
    if not name or name not in cfg["robots"]:
        raise SystemExit("还没有配对的机器人：先运行 rwc pair <机器人地址>")
    r = cfg["robots"][name]
    return RobotAPI(r["url"], r.get("token"), r.get("fingerprint")), name
