"""rwc 命令行（装在电脑上）：配对、看状态、调工具、急停、看事件、拍照、跑 MCP 桥。

  rwc pair rwc-h1a-1a2b.local            # 先在机器人背后长按确认键 3 s；核对屏上的证书指纹
  rwc pair rwc-h1a-1a2b.local --code 123456 --fingerprint 3A:9F:…（屏上的前 16 位）   # 不交互（给脚本、agent）
  rwc status
  rwc call look_at x=0 y=400 z=720
  rwc stop
  rwc mcp                                 # 给 agent 用
"""
from __future__ import annotations

import argparse
import base64
import getpass
import json
import sys
from urllib.parse import parse_qs, urlparse

from .client import ApiError, PinError, RobotAPI, api_for, load_config, save_config


def _val(s):
    if s in ("true", "false"):
        return s == "true"
    try:
        return int(s)
    except ValueError:
        pass
    try:
        return float(s)
    except ValueError:
        return s


def parse_args_kv(items):
    if len(items) == 1 and items[0].lstrip().startswith("{"):
        return json.loads(items[0])
    out = {}
    for it in items:
        if "=" not in it:
            raise SystemExit(f"参数要写成 名=值：{it}")
        k, v = it.split("=", 1)
        out[k] = _val(v)
    return out


def show(obj):
    print(json.dumps(obj, ensure_ascii=False, indent=1))


def _hex(x):
    return "".join(ch for ch in str(x).upper() if ch in "0123456789ABCDEF")


def parse_pair_uri(uri: str) -> dict:
    """解析面部屏二维码里的 rwc://pair?host=...&port=...&code=...[&fp=...] 配对链接。"""
    if not isinstance(uri, str) or any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in uri):
        raise ValueError("配对链接包含非法控制字符")
    u = urlparse(uri.strip())
    if u.scheme.lower() != "rwc" or u.netloc.lower() != "pair" or u.path not in ("", "/"):
        raise ValueError("配对链接必须以 rwc://pair? 开头")
    q = parse_qs(u.query, keep_blank_values=False)

    def one(key, required=False):
        vals = q.get(key) or []
        if len(vals) > 1:
            raise ValueError(f"配对链接里 {key} 重复")
        if not vals:
            if required:
                raise ValueError(f"配对链接缺少 {key}")
            return None
        if any(ord(c) < 0x20 or ord(c) == 0x7F for c in vals[0]):
            raise ValueError(f"配对链接里 {key} 包含非法控制字符")
        return vals[0].strip()

    host = one("host", required=True)
    if not host or any(ord(c) <= 0x20 or ord(c) == 0x7F or c in "/\\@?#" for c in host):
        raise ValueError(f"配对链接里的 host 无效：{host!r}")
    port = 8443
    port_s = one("port")
    if port_s is not None:
        if not port_s.isascii() or not port_s.isdigit():
            raise ValueError(f"配对链接里的 port 无效：{port_s!r}")
        port = int(port_s)
        if not 1 <= port <= 65535:
            raise ValueError(f"配对链接里的 port 超出 1–65535：{port}")
    code = one("code")
    if code is not None and (not code.isascii() or not code.isdigit() or not 4 <= len(code) <= 8):
        raise ValueError("配对链接里的 code 必须是 4–8 位数字")
    fp = one("fp")
    if fp is not None:
        stripped = fp.replace(":", "").strip()
        hx = _hex(stripped)
        if not 16 <= len(hx) <= 64 or len(hx) != len(stripped):
            raise ValueError("配对链接里的 fp 必须是 16–64 位十六进制指纹")
        fp = hx
    return {"host": host, "port": port, "code": code, "fingerprint": fp}


def cmd_pair(a):
    if getattr(a, "uri", None):
        try:
            parsed = parse_pair_uri(a.uri)
        except ValueError as e:
            raise SystemExit(str(e)) from e
        if a.host and a.host != parsed["host"]:
            raise SystemExit("不能同时指定不同的 host 和 --uri")
        a.host = parsed["host"]
        if a.port is None:
            a.port = parsed["port"]
        if not a.code and parsed["code"]:
            a.code = parsed["code"]
        if not a.fingerprint and parsed["fingerprint"]:
            a.fingerprint = parsed["fingerprint"]
    if not a.host:
        raise SystemExit("请提供机器人主机名或 IP，或使用 --uri 'rwc://pair?...'")
    if a.port is None:
        a.port = 8443
    scheme = "http" if a.http else "https"
    url = f"{scheme}://{a.host}:{a.port}"
    api = RobotAPI(url, insecure_no_pin=True)
    info = api.info()
    fp = api.seen_fingerprint
    print(f"机器人：{info['name']}（{info['model']}{'，模拟' if info.get('simulated') else ''}）")
    if fp:
        # 先确认连上的就是眼前这台：屏上显示证书指纹前 16 位；对不上可能是同一网络里有人冒充
        if a.fingerprint:
            if len(_hex(a.fingerprint)) < 16 or not _hex(fp).startswith(_hex(a.fingerprint)):
                raise PinError(f"证书指纹对不上：你给的是 {a.fingerprint}，连上的是 {fp[:23]}…。可能有人冒充机器人，先别配。")
        elif sys.stdin.isatty():
            print(f"证书指纹前 16 位：{fp[:23]}")
            if input("和机器人面部屏上显示的指纹一样吗？一样就输入 y：").strip().lower() not in ("y", "yes", "是"):
                raise SystemExit("没确认指纹，已停止。")
        else:
            raise SystemExit("不能交互确认指纹：请加 --fingerprint <屏上显示的指纹前 16 位>")
        api.fingerprint = fp                       # 发配对码的那条连接也钉在这张证书上
        api.insecure_no_pin = False
    if not info.get("pairing_open"):
        print("配对窗口没开：在机器人背后长按确认键 3 秒，屏幕上出现 6 位配对码后再继续。")
    code = a.code or getpass.getpass("配对码（6 位）：").strip()
    if a.role == "operator":
        print("要的是操作员令牌：发出配对码后 10 秒内，请在机器人背后短按一下确认键。")
    r = api.request("POST", "/v1/pair", {"code": code, "name": a.as_name, "role": a.role}, timeout=30)
    cfg = load_config()
    name = a.name or info["name"]
    cfg["robots"][name] = {"url": url, "token": r["token"], "fingerprint": fp, "role": r["role"], "token_id": r["id"]}
    cfg["default"] = cfg.get("default") or name
    save_config(cfg)
    print(f"配对成功：{name}，角色 {r['role']}。令牌已存到本机配置（权限 600），不会再显示。")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="rwc", description="RealWorldClaw H1A 命令行")
    ap.add_argument("--robot", help="用哪台（robots.json 里的名字）")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("pair", help="和机器人配对")
    p.add_argument("host", nargs="?", help="机器人主机名或 IP（传 --uri 时可省略）")
    p.add_argument("--uri", help="面部屏二维码配对链接（rwc://pair?host=...&port=...&code=...&fp=...）")
    p.add_argument("--port", type=int, default=None, help="默认 8443（--uri 里带 port 时取链接值）")
    p.add_argument("--name", help="这台机器人在本机叫什么")
    p.add_argument("--as", dest="as_name", default=getpass.getuser()[:40] or "me", help="这台电脑/这个 agent 叫什么")
    p.add_argument("--role", default="agent", choices=["observer", "agent", "operator"])
    p.add_argument("--code")
    p.add_argument("--fingerprint", help="屏上显示的证书指纹前 16 位（不交互配对时必填）")
    p.add_argument("--http", action="store_true", help="本机模拟器用")
    for n, h in [("status", "状态"), ("modules", "模块"), ("tools", "工具表"), ("stop", "立刻停"), ("resume", "恢复保护停止（operator）"),
                 ("events", "实时事件"), ("robots", "本机配过的机器人"), ("audit", "审计（operator）"), ("tokens", "令牌（operator）"),
                 ("mcp", "跑 MCP 桥（给 agent）")]:
        sp = sub.add_parser(n, help=h)
        if n == "audit":
            sp.add_argument("-n", type=int, default=50)
        if n == "tokens":
            sp.add_argument("--revoke")
        if n == "robots":
            sp.add_argument("--use")
    be = sub.add_parser("bench", help="检修模式（operator）：避障、防跌落、防撞都不起作用，限速 60 mm/s，到时自动关")
    be.add_argument("--seconds", type=float, default=120.0, help="开多久，最长 600（默认 120）")
    be.add_argument("--off", action="store_true", help="现在就关")
    ft = sub.add_parser("face-type", help="换了前壳后告诉机器人（operator）：F0 标准面罩 F1 全屏面 F2 隐私面 F3 开放面")
    ft.add_argument("face", choices=["F0", "F1", "F2", "F3"])
    fk = sub.add_parser("fingertip", help="换了 P1 的指尖后告诉机器人（operator）：rwc fingertip right finray")
    fk.add_argument("hand", choices=["left", "right"])
    fk.add_argument("kit", choices=["hard", "finray"])
    c = sub.add_parser("call", help="调一个工具：rwc call look yaw=20 pitch=0")
    c.add_argument("tool")
    c.add_argument("args", nargs="*")
    s = sub.add_parser("snapshot", help="拍照存文件")
    s.add_argument("camera", choices=["head", "right_wrist", "left_wrist"])
    s.add_argument("-o", "--out")
    doc = sub.add_parser("doctor", help="离线自检与点亮前诊断（不联网、不碰硬件）")
    doc.add_argument("--json", action="store_true", help="以 JSON 格式输出")
    doc.add_argument("--repo-root", default=None, help="指定仓库根目录或 software/humanoid-a 目录")
    doc.add_argument("--tls-pin", default=None, help="校验 TLS SHA-256 指纹格式（64 位十六进制，可选 sha256:）")
    doc.add_argument("--insecure-no-pin", action="store_true", help="标记跳过 TLS 指纹固定（输出 WARN）")
    bt = sub.add_parser("base-test", help="底盘抬升安全点动自检（须先将 4 轮架在 M1 支架上悬空 ≥ 20 mm）")
    bt.add_argument("--wheels-lifted", action="store_true", help="确认 4 只全向轮已悬空 ≥ 20 mm（必填）")
    bt.add_argument("--dry-run", action="store_true", help="仅打印计划点动序列，不连接机器人")
    bt.add_argument("--speed", type=float, default=0.03, help="线速度 m/s（钳位 0.01..0.05，默认 0.03）")
    bt.add_argument("--yaw", type=float, default=0.10, help="角速度 rad/s（钳位 0.05..0.20，默认 0.10）")
    bt.add_argument("--step-s", type=float, default=0.3, help="单步时长 s（钳位 0.1..1.0，默认 0.3）")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "doctor":
            from .doctor import run_cli as doctor_cli
            return doctor_cli(a)
        if a.cmd == "base-test":
            from .bringup import run_cli as base_test_cli
            return base_test_cli(a, api_factory=lambda: api_for(a.robot)[0])
        if a.cmd == "pair":
            return cmd_pair(a)
        if a.cmd == "robots":
            cfg = load_config()
            if a.use:
                if a.use not in cfg["robots"]:
                    raise SystemExit(f"没有 {a.use}")
                cfg["default"] = a.use
                save_config(cfg)
            return show({"default": cfg.get("default"), "robots": {k: {"url": v["url"], "role": v.get("role")}
                                                                    for k, v in cfg["robots"].items()}})
        if a.cmd == "mcp":
            from .mcp_server import main as mcp_main
            return mcp_main(["--robot", a.robot] if a.robot else [])
        api, _ = api_for(a.robot)
        if a.cmd == "status":
            return show(api.status())
        if a.cmd == "modules":
            return show(api.request("GET", "/v1/modules"))
        if a.cmd == "tools":
            for t in api.tools()["tools"]:
                print(f"{t['name']:<18} {t['description']}")
            return
        if a.cmd == "stop":
            return show(api.stop())
        if a.cmd == "resume":
            print("请在 10 秒内按一下机器人背部的确认键……", file=sys.stderr)
            return show(api.request("POST", "/v1/resume", {}, timeout=20))
        if a.cmd == "bench":
            if not a.off:
                print("检修模式里机器人看不见障碍和台阶，要有人看着。请在 10 秒内按一下机器人背部的确认键……", file=sys.stderr)
            return show(api.bench(0 if a.off else a.seconds))
        if a.cmd == "face-type":
            return show(api.request("POST", "/v1/face_type", {"face": a.face}))
        if a.cmd == "fingertip":
            return show(api.request("POST", "/v1/fingertip_kit", {"hand": a.hand, "kit": a.kit}))
        if a.cmd == "call":
            r = api.call(a.tool, parse_args_kv(a.args))
            if "image_base64" in r:
                r["image_base64"] = f"<{len(r['image_base64'])} 字符，用 rwc snapshot 存图>"
            return show(r)
        if a.cmd == "snapshot":
            r = api.call("camera_snapshot", {"camera": a.camera})
            ext = ".png" if r.get("mime") == "image/png" else ".jpg"
            out = a.out or f"{a.camera}{ext}"
            with open(out, "wb") as f:
                f.write(base64.b64decode(r["image_base64"]))
            return print(f"已存 {out}" + (f"（{r['note']}）" if r.get("note") else ""))
        if a.cmd == "events":
            for ev in api.events():
                print(json.dumps(ev, ensure_ascii=False))
            return
        if a.cmd == "audit":
            return show(api.request("GET", f"/v1/audit?n={a.n}"))
        if a.cmd == "tokens":
            if a.revoke:
                return show(api.request("DELETE", f"/v1/tokens/{a.revoke}"))
            return show(api.request("GET", "/v1/tokens"))
    except ApiError as e:
        print(f"失败：{e.body.get('message', e)}" + (f"\n建议：{e.body['hint']}" if e.body.get("hint") else ""), file=sys.stderr)
        return 2
    except PinError as e:
        print(f"安全检查不过：{e}", file=sys.stderr)
        return 3
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main() or 0)
