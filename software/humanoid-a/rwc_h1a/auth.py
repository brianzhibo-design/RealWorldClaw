"""配对和令牌（RWC-H1A-NET-001 第 4 节）。

- 配对窗口只能在机器人跟前打开：长按背部确认键 3 s → 面部屏幕显示 6 位配对码和证书指纹前 16 位，120 s 有效；
  输错 5 次窗口关闭，要重新长按。一次长按只发一个令牌。
- 令牌：rwc_ + 32 字节随机数（256 位）。机器人只存 SHA-256，不存原文；令牌原文只在配对成功那一次返回。
- 角色：observer 只看状态；agent 能调用动作工具；operator 另外能看审计、吊销令牌、恢复保护停止、设面型号。
- 要 operator 令牌：配对码对了之后，还要人在机器人跟前 10 s 内短按一下确认键（server.py 里做）。
  这样已经配过的 agent 就算从屏上读到配对码，也给不了自己操作员权限。
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import threading
import time

ROLES = ("observer", "agent", "operator")


class AuthError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code, self.message = code, message


def _h(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class Auth:
    def __init__(self, path=None):
        self.path = path
        self.lock = threading.Lock()
        self.tokens = []
        self.pairing = None
        self._saved_at = time.monotonic()
        if path and os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                self.tokens = json.load(f).get("tokens", [])

    def _save(self):
        if not self.path:
            return
        os.makedirs(os.path.dirname(os.path.abspath(self.path)), exist_ok=True)
        self._saved_at = time.monotonic()
        tmp = self.path + ".tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"tokens": self.tokens}, f, ensure_ascii=False, indent=1)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, self.path)

    # ------------------------------------------------------------ 配对
    def start_pairing(self, seconds=120):
        with self.lock:
            code = f"{secrets.randbelow(10 ** 6):06d}"
            self.pairing = {"code": code, "expires": time.monotonic() + seconds, "tries": 0}
            return code

    def pairing_open(self):
        p = self.pairing
        return bool(p and time.monotonic() < p["expires"])

    def claim(self, code, name, role="agent"):
        """核对配对码。对了就关窗口（一次长按只发一个令牌）；令牌由 issue() 发。"""
        if role not in ROLES:
            raise AuthError("E_PAYLOAD", f"role 只能是 {ROLES}")
        if not isinstance(name, str) or not 1 <= len(name) <= 40 or any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in name):
            raise AuthError("E_PAYLOAD", "name 要 1–40 个字符，且不能含控制字符或换行")
        with self.lock:
            p = self.pairing
            if not p or time.monotonic() >= p["expires"]:
                self.pairing = None
                raise AuthError("E_PAIRING_CLOSED", "配对窗口没开或已过期：在机器人背后长按确认键 3 秒")
            if not hmac.compare_digest(str(code).encode(), p["code"].encode()):
                p["tries"] += 1
                if p["tries"] >= 5:
                    self.pairing = None
                    raise AuthError("E_PAIRING_CLOSED", "配对码错 5 次，窗口已关；重新长按确认键")
                raise AuthError("E_PAIRING_CODE", f"配对码不对（还能试 {5 - p['tries']} 次）")
            self.pairing = None
        return True

    def issue(self, name, role):
        with self.lock:
            token = "rwc_" + secrets.token_urlsafe(32)
            rec = {"id": secrets.token_hex(4), "name": name, "role": role, "sha256": _h(token),
                   "created": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "last_used": None}
            self.tokens.append(rec)
            self._save()
            return token, rec

    def pair(self, code, name, role="agent"):
        self.claim(code, name, role)
        return self.issue(name, role)

    # ------------------------------------------------------------ 校验和管理
    def check(self, token):
        if not token or not token.startswith("rwc_"):
            return None
        h = _h(token)
        with self.lock:
            for t in self.tokens:
                if hmac.compare_digest(t["sha256"], h):
                    t["last_used"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
                    if time.monotonic() - self._saved_at > 600:      # 最近使用时间 10 分钟落一次盘（省 SD 卡）
                        self._save()
                    return {"id": t["id"], "name": t["name"], "role": t["role"]}
        return None

    def list(self):
        with self.lock:
            return [{k: v for k, v in t.items() if k != "sha256"} for t in self.tokens]

    def revoke(self, tid):
        with self.lock:
            n = len(self.tokens)
            self.tokens = [t for t in self.tokens if t["id"] != tid]
            self._save()
            return len(self.tokens) < n
