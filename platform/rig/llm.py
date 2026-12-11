"""真实大模型的适配器：一个 Anthropic 接口，一个按 OpenAI 接口格式转接的接口（国内多数模型提供这种格式）。

都满足 `agent.LanguageModel`：`model_id` + `complete(system, user) -> str`。只用标准库（urllib），不依赖任何 SDK。

**使用前提（现在都不满足，所以没有任何外部请求发出过）：**
- 选定模型并提供密钥之前，不要实例化这两个类去调用。构造时必须显式给出 `model_id` 和密钥
  （`api_key` 或环境变量名），缺任何一个就报错，不会悄悄用默认模型或空密钥发请求。
- 密钥只留在内存里：不写进采集包、不进日志、不出现在异常信息里。
  写进采集包的只有 `model_id`、`provider` 和接口地址的主机名。
- 请求格式取自两家的公开接口约定（Anthropic Messages API；OpenAI Chat Completions），
  **没有对着真实服务调用过，响应解析只用合成的响应测过**。
- 接真实模型会把指令文字和质检结论发到外部服务：这些内容不含图像、不含操作者个人信息，使用前请先确认可以发送。
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request
from typing import Callable, Optional

ANTHROPIC_VERSION = "2023-06-01"          # Anthropic Messages API 的版本头
Transport = Callable[[str, dict, bytes, float], tuple]     # (url, headers, body, timeout_s) -> (status, body_bytes)


class ModelError(RuntimeError):
    """调用模型失败（网络、状态码、响应格式）。Director 会捕获它并退回固定模板。"""


class ModelConfigError(ValueError):
    """缺模型名或密钥。"""


def _urllib_transport(url: str, headers: dict, body: bytes,        # pragma: no cover - 真实网络
                      timeout_s: float) -> tuple:
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:       # noqa: S310 - 地址由调用方显式给出
            return resp.status, resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise ModelError(f"request failed: {type(exc).__name__}") from None     # 不带原始信息，免得带出地址或头


def _resolve_key(api_key: Optional[str], api_key_env: Optional[str]) -> str:
    key = api_key or (os.environ.get(api_key_env or "") if api_key_env else None)
    if not key:
        raise ModelConfigError("没有提供密钥（api_key 或 api_key_env）；密钥没有给之前不会发出任何请求")
    return key


def _need(model_id: str) -> str:
    if not model_id or not model_id.strip():
        raise ModelConfigError("必须显式指定 model_id，没有默认模型")
    return model_id.strip()


class _Base:
    provider = ""

    def __init__(self, model_id: str, *, base_url: str, api_key: Optional[str] = None,
                 api_key_env: Optional[str] = None, max_tokens: int = 300, temperature: float = 0.7,
                 timeout_s: float = 20.0, transport: Optional[Transport] = None) -> None:
        self.model_id = _need(model_id)
        self._key = _resolve_key(api_key, api_key_env)
        self.base_url = base_url.rstrip("/")
        self.max_tokens, self.temperature, self.timeout_s = max_tokens, temperature, timeout_s
        self._transport = transport or _urllib_transport
        self.calls = 0

    def __repr__(self) -> str:                         # 不打印密钥
        return f"{type(self).__name__}(model_id={self.model_id!r}, host={self.host!r})"

    @property
    def host(self) -> str:
        return urllib.parse.urlparse(self.base_url).netloc

    def info(self) -> dict:
        return {"provider": self.provider, "host": self.host}

    def _post(self, url: str, headers: dict, payload: dict) -> dict:
        self.calls += 1
        status, body = self._transport(url, headers, json.dumps(payload).encode("utf-8"), self.timeout_s)
        if status != 200:
            detail = ""
            try:
                err = json.loads(body).get("error")
                detail = (err.get("message") if isinstance(err, dict) else str(err))[:200] if err else ""
            except (ValueError, AttributeError):
                pass
            raise ModelError(f"HTTP {status} {detail}".strip().replace(self._key, "***"))
        try:
            return json.loads(body)
        except ValueError:
            raise ModelError("response is not JSON") from None


class AnthropicModel(_Base):
    """Anthropic Messages API（`POST {base_url}/v1/messages`）。"""

    provider = "anthropic"

    def __init__(self, model_id: str, *, base_url: str = "https://api.anthropic.com", **kw) -> None:
        super().__init__(model_id, base_url=base_url, **kw)

    def complete(self, system: str, user: str) -> str:
        data = self._post(f"{self.base_url}/v1/messages",
                          {"content-type": "application/json", "x-api-key": self._key,
                           "anthropic-version": ANTHROPIC_VERSION},
                          {"model": self.model_id, "max_tokens": self.max_tokens, "system": system,
                           "messages": [{"role": "user", "content": user}], "temperature": self.temperature})
        blocks = data.get("content")
        if not isinstance(blocks, list):
            raise ModelError("unexpected response shape")
        return "".join(b.get("text", "") for b in blocks if isinstance(b, dict) and b.get("type") == "text").strip()


class OpenAICompatModel(_Base):
    """按 OpenAI 接口格式转接的 Chat Completions（`POST {base_url}/chat/completions`）。base_url 要含版本段，如 `https://host/v1`。"""

    provider = "openai-compatible"

    def __init__(self, model_id: str, *, base_url: str, **kw) -> None:
        if not base_url:
            raise ModelConfigError("OpenAI 格式接口必须显式给出 base_url")
        super().__init__(model_id, base_url=base_url, **kw)

    def complete(self, system: str, user: str) -> str:
        data = self._post(f"{self.base_url}/chat/completions",
                          {"content-type": "application/json", "authorization": f"Bearer {self._key}"},
                          {"model": self.model_id, "max_tokens": self.max_tokens, "temperature": self.temperature,
                           "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]})
        try:
            content = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError):
            raise ModelError("unexpected response shape") from None
        if isinstance(content, list):                      # 个别服务返回分段内容
            content = "".join(p.get("text", "") for p in content if isinstance(p, dict))
        return (content or "").strip()


def build_model(spec: str, *, api_key_env: str = "RWC_LLM_API_KEY", **kw):
    """从命令行写法造模型：`anthropic:<model_id>` 或 `openai:<model_id>@<base_url>`。密钥从环境变量取。"""
    kind, _, rest = spec.partition(":")
    if kind == "anthropic" and rest:
        return AnthropicModel(rest, api_key_env=api_key_env, **kw)
    if kind == "openai" and "@" in rest:
        model, _, base = rest.partition("@")
        return OpenAICompatModel(model, base_url=base, api_key_env=api_key_env, **kw)
    raise ModelConfigError("写法是 anthropic:<model_id> 或 openai:<model_id>@<base_url>")
