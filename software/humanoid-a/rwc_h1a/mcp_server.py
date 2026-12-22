"""MCP 桥：让支持 MCP 的 agent（桌面客户端、命令行 agent、自己写的 agent）把机器人当工具用。

在电脑上跑（不在机器人上）：rwc mcp [--robot 名字]
它通过标准输入输出说 MCP（JSON-RPC 2.0，一行一条），再用局域网接口（HTTPS + 令牌 + 证书钉扎）去调机器人。
模块插拔后工具会变：这里收到机器人的 tools_changed 事件，就给 agent 发 notifications/tools/list_changed；
机器人重启过（/v1/info 的 boot 变了）也发一次。告警（warning/critical）事件转成 notifications/message。
另外每个工具结果里都带 alerts（上次调用以来的新告警），不看通知的 agent 也能看到。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time
from urllib.parse import urlparse

from . import kin
from .client import ApiError, PinError, RobotAPI, api_for

SUPPORTED = ["2025-06-18", "2025-03-26", "2024-11-05"]
MAX_WORKERS = 8

_D, _F = kin.WORKSPACE["down"], kin.WORKSPACE["forward"]       # 可达范围只有 kin.WORKSPACE 一份，这里按它拼，不手写数字
INSTRUCTIONS = f"""You are connected to a REAL robot (RWC-H1A: about 0.85 m tall, two 5-joint arms, swappable hands, \
an omni-wheel base, a head camera). Things you do move real objects near real people.
- Start with robot_status, then camera_snapshot(head). Look before every move; look again after.
- Coordinates are millimetres in the robot frame: origin on the floor under the robot, x to the robot's right, \
y forward, z up. The shoulders are at z {kin.SHOULDER[2]:.0f}, so a normal desk (z 720-760) is above them.
- Reach: grasping from above (approach=down) only works on low surfaces, tool tip z {_D['z'][0]:.0f}-{_D['z'][1]:.0f} \
just in front of a shoulder (y {_D['low_y'][0]:.0f}-{_D['high_y'][1]:.0f}). On a desk, grasp from the front \
(approach=forward): things at least 60 mm tall, tip z up to {_F['z'][1]:.0f}, y {_F['desk_y'][0]:.0f}-{_F['desk_y'][1]:.0f}. \
Drive the base close first; use arm_reach dry_run=true to check before moving.
- Prefer arm_pose and arm_reach over arm_joints. Grasp: hand_open, arm_reach next to the object, approach in small \
steps, hand_grasp, check 'holding', lift.
- Every tool result may carry 'alerts' (new warnings since your last call): read them before the next move.
- Move the base at most 1 m per call and look in between. Never drive with an arm stretched out unless needed.
- If a result says rejected/aborted, read 'hint' and change the plan; do not retry the same call blindly.
- If anything unexpected happens (someone close, something falling, a noise), call stop_all first, then ask the human.
- The robot refuses unsafe commands itself; that is a safety layer, not a puzzle to work around.
中文：这是一台真机器人。先 robot_status、先看再动；坐标单位 mm（x 右、y 前、z 上）；肩高 60.5 cm，书桌比肩高，桌上的东西只能从正面夹；\
结果里的 alerts 先看；被拒绝就按 hint 改计划；有意外先 stop_all 再问人。"""


class Bridge:
    def __init__(self, api: RobotAPI, label, max_workers=MAX_WORKERS):
        self.api = api
        self.label = label
        self.out_lock = threading.Lock()
        self.ready = False
        self._slots = threading.BoundedSemaphore(max_workers)

    def send(self, obj):
        with self.out_lock:
            sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
            sys.stdout.flush()

    def reply(self, mid, result=None, error=None):
        msg = {"jsonrpc": "2.0", "id": mid}
        if error:
            msg["error"] = error
        else:
            msg["result"] = result
        self.send(msg)

    def watch_events(self):
        last, boot, delay = 0, None, 1.0
        changed = {"jsonrpc": "2.0", "method": "notifications/tools/list_changed"}
        while True:
            try:
                b = self.api.info().get("boot")
                if b != boot:
                    if boot is not None:                       # 机器人重启过：事件号从头算，工具表也可能变了
                        last = 0
                        if self.ready:
                            self.send(changed)
                    boot = b
                for ev in self.api.events(last):
                    delay = 1.0
                    last = ev.get("id", last)
                    if not self.ready:
                        continue
                    if ev.get("event") == "tools_changed":
                        self.send(changed)
                    elif ev.get("severity") in ("warning", "critical"):
                        self.send({"jsonrpc": "2.0", "method": "notifications/message",
                                   "params": {"level": ev["severity"], "logger": "rwc-h1a",
                                              "data": {k: ev.get(k) for k in ("event", "module", "severity", "data")}}})
            except Exception:                                  # noqa: BLE001 断线就稍后重连
                pass
            time.sleep(delay)                                  # 正常断开也歇一下；连不上就 1、2、4…最多 30 秒重试
            delay = min(delay * 2.0, 30.0)

    def handle(self, msg):
        mid, method, params = msg.get("id"), msg.get("method"), msg.get("params") or {}
        if method == "initialize":
            ver = params.get("protocolVersion")
            return self.reply(mid, {"protocolVersion": ver if ver in SUPPORTED else SUPPORTED[0],
                                    "capabilities": {"tools": {"listChanged": True}, "logging": {}},
                                    "serverInfo": {"name": "rwc-h1a", "title": f"RealWorldClaw H1A ({self.label})",
                                                   "version": "0.1.0"},
                                    "instructions": INSTRUCTIONS})
        if method == "notifications/initialized":
            self.ready = True
            return None
        if method == "ping":
            return self.reply(mid, {})
        if method == "logging/setLevel":
            return self.reply(mid, {})
        if method == "tools/list":
            try:
                tools = self.api.tools()["tools"]
            except (ApiError, PinError, OSError) as e:
                return self.reply(mid, error={"code": -32000, "message": f"连不上机器人：{e}"})
            return self.reply(mid, {"tools": [{"name": t["name"], "description": t["description"],
                                               "inputSchema": t["inputSchema"]} for t in tools]})
        if method == "tools/call":
            name, args = params.get("name"), params.get("arguments") or {}
            try:
                res = self.api.call(name, args)
                is_err = False
            except ApiError as e:
                res, is_err = e.body, True
            except (PinError, OSError) as e:
                res, is_err = {"ok": False, "code": "E_LINK", "message": f"连不上机器人：{e}",
                               "hint": "机器人可能关机或换了网络；人工检查前不要继续下动作指令。"}, True
            content = []
            if isinstance(res, dict) and "image_base64" in res:
                res = dict(res)
                content.append({"type": "image", "data": res.pop("image_base64"), "mimeType": res.get("mime", "image/jpeg")})
            content.insert(0, {"type": "text", "text": json.dumps(res, ensure_ascii=False)})
            return self.reply(mid, {"content": content, "isError": is_err})
        if mid is not None:
            return self.reply(mid, error={"code": -32601, "message": f"不支持 {method}"})
        return None

    def _spawn(self, msg, release):
        def run():
            try:
                self.handle(msg)
            except Exception as e:                               # noqa: BLE001
                mid = msg.get("id")
                if mid is not None:
                    self.reply(mid, error={"code": -32603, "message": f"内部错误：{e}"})
            finally:
                if release:
                    self._slots.release()
        t = threading.Thread(target=run, daemon=True)
        try:
            t.start()
        except BaseException:
            if release:
                self._slots.release()
            raise

    def _dispatch(self, msg):
        if not isinstance(msg, dict):
            return self.send({"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "请求要是 JSON 对象"}})
        if msg.get("method") == "tools/call":
            params = msg.get("params")
            urgent = isinstance(params, dict) and params.get("name") == "stop_all"
            if not urgent and not self._slots.acquire(blocking=False):
                mid = msg.get("id")
                if mid is not None:
                    body = {"ok": False, "code": "E_BUSY", "message": "并发工具调用数已达上限",
                            "hint": "等正在执行的工具返回再发；紧急情况可直接调用 stop_all。"}
                    self.reply(mid, {"content": [{"type": "text", "text": json.dumps(body, ensure_ascii=False)}], "isError": True})
                return None
            self._spawn(msg, release=not urgent)
            return None
        if msg.get("method") == "tools/list":                  # 要问机器人，可能等很久：放到线程里，读取这边不停，stop_all 才不排队
            self._spawn(msg, release=False)
            return None
        return self.handle(msg)

    def serve(self):
        threading.Thread(target=self.watch_events, daemon=True).start()
        for line in sys.stdin:
            line = line.strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except json.JSONDecodeError:
                self.send({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "不是 JSON"}})
                continue
            if isinstance(msg, list):                          # 2025-03-26 的批量
                for m in msg:
                    self._dispatch(m)
            else:
                self._dispatch(msg)


def _read_token(a):
    if a.token and a.token_file:
        raise SystemExit("--token 和 --token-file 不能同时指定")
    if a.token_file:
        try:
            with open(os.path.expanduser(a.token_file), encoding="utf-8") as f:
                tok = f.read().strip()
        except OSError as e:
            raise SystemExit(f"读不到令牌文件 {a.token_file}：{e}") from e
        if not tok:
            raise SystemExit(f"令牌文件为空：{a.token_file}")
        return tok
    if a.token is not None:
        return a.token
    return (os.environ.get("RWC_TOKEN") or "").strip() or None


def main(argv=None):
    ap = argparse.ArgumentParser(description="RWC-H1A 的 MCP 桥（标准输入输出）")
    ap.add_argument("--robot", help="robots.json 里的名字；不填用默认")
    ap.add_argument("--url", help="机器人地址；给了就不读 robots.json")
    ap.add_argument("--token", help="令牌（命令行参数可能被同机 ps 看到；优先用 --robot、--token-file 或 RWC_TOKEN）")
    ap.add_argument("--token-file", help="从文件读取令牌（去首尾空白；优先于 --token）")
    ap.add_argument("--fingerprint", help="HTTPS 证书指纹（--url https:// 时必填，除非加 --insecure-no-pin）")
    ap.add_argument("--insecure-no-pin", action="store_true", help="明确跳过 HTTPS 证书指纹校验（不安全，仅调试用）")
    a = ap.parse_args(argv)
    if a.url:
        fp = (a.fingerprint or "").strip() or None
        if urlparse(a.url).scheme == "https" and not fp and not a.insecure_no_pin:
            raise SystemExit("安全检查不过：使用 https:// 时必须提供 --fingerprint；"
                             "若明确跳过证书校验，请加 --insecure-no-pin（不安全）。")
        api, label = RobotAPI(a.url, _read_token(a), fp, insecure_no_pin=a.insecure_no_pin), a.url
    else:
        api, label = api_for(a.robot)
    Bridge(api, label).serve()


if __name__ == "__main__":
    main()
