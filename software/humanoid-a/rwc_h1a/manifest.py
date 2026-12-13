"""模块清单：读取、摘要、参数检查（钳制 / 拒绝）、按清单生成 agent 工具。

参数检查的规则和核心固件一致（firmware/h-core/src/core.cpp 的 Core::check_invoke 是同一套规则的 C++ 版，
build.sh 用 tools/gen_vectors.py 生成的 568 条对照逐条比过）：
- 参数缺失或类型错 → E_PAYLOAD；
- 超出器件物理范围 range → E_LIMIT（拒绝）；
- 超出生效上限（清单硬上限，或人工在硬上限以内调低的值）→ 按上限的 on_exceed.arg：clamp 钳到上限并回 W_CLAMPED，reject 拒绝并回 E_LIMIT。
"""
from __future__ import annotations

import hashlib
import json
import os
import re

from .proto import frame as F


class ManifestError(ValueError):
    pass


def canonical(m: dict) -> bytes:
    return json.dumps(m, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def digest(m: dict) -> bytes:
    """清单摘要：规范化 JSON 的 SHA-256 前 8 字节（v2 第 9.1 节），写在识别芯片 0x30。"""
    return hashlib.sha256(canonical(m)).digest()[:8]


class Manifest:
    def __init__(self, data: dict, key: str = ""):
        for f in ("rwc_manifest", "identity", "interface", "power", "mechanical"):
            if f not in data:
                raise ManifestError(f"{key}: 缺必填字段 {f}")
        self.data = data
        self.key = key
        idn = data["identity"]
        self.vendor_id = idn["vendor_id"]
        self.product_id = idn["product_id"]
        self.model = idn["model"]
        self.version = idn["manifest_version"]
        self.name = idn.get("name", {})
        self.props = {p["id"]: p for p in data.get("properties", [])}
        self.actions = {a["id"]: a for a in data.get("actions", [])}
        self.events = {e["id"]: e for e in data.get("events", [])}
        self.limits = {lm["id"]: lm for lm in data.get("limits", [])}
        self.x_h = data.get("x_h", {})
        self.x_tool = data.get("x_tool", {})
        self.digest = digest(data)
        if self.is_function() and "stop" not in self.actions and data["interface"].get("type") != "passive":
            raise ManifestError(f"{key}: 功能模块必须有 stop 动作")

    def is_function(self):
        return self.data["identity"].get("class") == "function"

    @property
    def short(self):
        """型号简称：去掉厂商前缀、转小写、非字母数字换下划线（v2 第 10.2 节）。"""
        m = self.model
        if m.upper().startswith("RWC-"):
            m = m[4:]
        return re.sub(r"[^a-z0-9]+", "_", m.lower()).strip("_")

    def limit_of(self, target: str, lowered: dict | None = None):
        """target：'动作.参数' 或 '属性'。返回生效的 (min, max, on_exceed, limit_id)，没有上限返回 None。"""
        for lid, lm in self.limits.items():
            if target in lm.get("applies_to", []):
                lo, hi = lm.get("min"), lm.get("max")
                if lowered and lid in lowered:
                    lw = lowered[lid]
                    if "max" in lw and hi is not None:
                        hi = min(hi, lw["max"])
                    if "min" in lw and lo is not None:
                        lo = max(lo, lw["min"])
                return lo, hi, lm.get("on_exceed", {}), lid
        return None

    def check_invoke(self, action_id: str, args: dict, caller: str, lowered: dict | None = None):
        """返回 (status, applied, code, detail)。status：accepted / clamped / rejected。"""
        a = self.actions.get(action_id)
        if a is None:
            return "rejected", {}, F.E_UNKNOWN_ITEM, f"没有动作 {action_id}"
        if caller not in a.get("callers", []):
            return "rejected", {}, F.E_PERMISSION, f"{action_id} 不允许 {caller} 调用"
        if not isinstance(args, dict):
            return "rejected", {}, F.E_PAYLOAD, "args 必须是映射"
        applied, clamped = {}, []
        for spec in a.get("args", []):
            aid = spec["id"]
            if aid not in args:
                return "rejected", {}, F.E_PAYLOAD, f"缺参数 {aid}"
            v = args[aid]
            t = spec.get("type")
            if t in ("number", "integer"):
                if isinstance(v, bool) or not isinstance(v, (int, float)):
                    return "rejected", {}, F.E_PAYLOAD, f"{aid} 必须是数"
                if v != v or v in (float("inf"), float("-inf")):
                    return "rejected", {}, F.E_PAYLOAD, f"{aid} 不是有限数"
                rng = spec.get("range")
                if rng and not (rng[0] <= v <= rng[1]):
                    return "rejected", {}, F.E_LIMIT, f"{aid}={v} 超出器件范围 {rng}"
                lim = self.limit_of(f"{action_id}.{aid}", lowered)
                if lim:
                    lo, hi, on, lid = lim
                    over = (hi is not None and v > hi) or (lo is not None and v < lo)
                    if over:
                        if on.get("arg", "reject") == "clamp":
                            v = min(hi, v) if hi is not None else v
                            v = max(lo, v) if lo is not None else v
                            clamped.append(aid)
                        else:
                            return "rejected", {}, F.E_LIMIT, f"{aid}={args[aid]} 超过上限 {lid}"
                if t == "integer":
                    v = int(round(v))
            elif t == "boolean":
                if not isinstance(v, bool):
                    return "rejected", {}, F.E_PAYLOAD, f"{aid} 必须是 true/false"
            elif t == "enum":
                if v not in spec.get("values", []):
                    return "rejected", {}, F.E_PAYLOAD, f"{aid} 只能取 {spec.get('values')}"
            applied[aid] = v
        if clamped:
            return "clamped", applied, F.W_CLAMPED, "已钳到上限：" + ",".join(clamped)
        return "accepted", applied, F.OK, ""


class Registry:
    """离线副本：按（厂商号, 产品号）查清单（v2 第 4.5 节）。"""

    def __init__(self):
        self.by_id = {}
        self.by_key = {}

    def add(self, m: Manifest):
        self.by_id[(m.vendor_id, m.product_id)] = m
        self.by_key[m.key] = m

    def find(self, vendor_id, product_id, digest_bytes=None):
        m = self.by_id.get((vendor_id, product_id))
        if m is None:
            return None, F.E_MANIFEST_MISSING
        if digest_bytes is not None and bytes(digest_bytes) != m.digest:
            return None, F.E_MANIFEST_MISMATCH
        return m, F.OK

    @classmethod
    def load_dir(cls, path):
        r = cls()
        for fn in sorted(os.listdir(path)):
            if fn.endswith(".json") and fn != "digests.json":
                with open(os.path.join(path, fn), encoding="utf-8") as f:
                    r.add(Manifest(json.load(f), key=fn[:-5]))
        return r


def default_dir():
    here = os.path.dirname(os.path.abspath(__file__))
    for p in (os.path.join(here, "..", "manifests"), "/usr/share/rwc/manifests"):
        if os.path.isdir(p):
            return os.path.normpath(p)
    raise FileNotFoundError("找不到 manifests 目录")


# ------------------------------------------------------------------ 按清单生成工具（v2 第 10.2 节）
def _schema_for(spec, m: Manifest, target: str, lowered=None):
    t = spec.get("type")
    desc = spec.get("description", {}).get("zh", "")
    if t in ("number", "integer"):
        s = {"type": "number" if t == "number" else "integer", "description": f"{desc}（单位 {spec.get('unit', '')}）"}
        lo, hi = (spec.get("range") or [None, None])
        lim = m.limit_of(target, lowered)
        if lim:
            llo, lhi = lim[0], lim[1]
            lo = llo if llo is not None and (lo is None or llo > lo) else lo
            hi = lhi if lhi is not None and (hi is None or lhi < hi) else hi
        if lo is not None:
            s["minimum"] = lo
        if hi is not None:
            s["maximum"] = hi
        return s
    if t == "boolean":
        return {"type": "boolean", "description": desc}
    if t == "enum":
        return {"type": "string", "enum": spec.get("values", []), "description": desc}
    return {"description": desc}


def module_tools(port: int, m: Manifest, lowered=None):
    """返回 [(工具名, 描述, 输入 schema, ('invoke', 动作id) 或 ('read', None))]。
    只生成 callers 含 agent 且不需要按键确认的项；不生成改上限、上电、放行未知模块的工具（R-H3）。"""
    pre = f"p{port}_{m.short}_"
    tools = []
    for aid, a in m.actions.items():
        if "agent" not in a.get("callers", []) or a.get("confirm", "none") == "physical":
            continue
        props = {s["id"]: _schema_for(s, m, f"{aid}.{s['id']}", lowered) for s in a.get("args", [])}
        schema = {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}
        tools.append((pre + aid, a["description"]["zh"], schema, ("invoke", aid)))
    readable = [pid for pid, p in m.props.items() if "agent" in p.get("callers", [])]
    if readable:
        schema = {"type": "object", "properties": {"props": {"type": "array", "items": {"type": "string", "enum": readable},
                                                             "description": "要读的属性；不填 = 全部"}},
                  "additionalProperties": False}
        tools.append((pre + "read", f"读 {m.name.get('zh', m.model)} 的状态：" + "、".join(readable), schema, ("read", None)))
    return tools
