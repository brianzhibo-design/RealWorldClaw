"""机器人守护进程（树莓派上由 systemd 起：deploy/rwc-robotd.service）。

真机：python3 -m rwc_h1a.robotd --config /etc/rwc/robot.json --core /dev/rwc-core
模拟：python3 -m rwc_h1a.robotd --sim --http --port 8765 --pair-now     （本机开发，不需要机器人；--http 只听 127.0.0.1）

配置文件 /etc/rwc/robot.json（install.sh 生成）：{"name": "...", "port": 8443}，可加 "face_type"、"core"、"bind"；命令行参数优先。
面型号平时存在屏板里（rwc face-type F2 设）；配置里写了 face_type 就每次启动以配置为准。
"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import re
import shutil
import signal
import socket
import subprocess

from .auth import Auth
from .core_client import CoreClient, open_serial, open_tcp
from .face import FaceLink, SimFace
from .manifest import Registry, default_dir
from .media import Cameras, SimCameras
from .robot import Robot
from .safety import Audit
from .server import ApiServer

log = logging.getLogger("rwc.robotd")
_CN_RE = re.compile(r"^[A-Za-z0-9._ -]{1,64}$")


def ensure_cert(tls_dir, cn):
    """没有证书就生成一张自签证书（RSA 2048，10 年）。私钥权限 600，只在本机。"""
    if not isinstance(cn, str) or not _CN_RE.fullmatch(cn) or not cn.strip():
        raise ValueError("证书 CN 只能是 1–64 个 ASCII 字母、数字、点、下划线、连字符或空格，且不能含 '/' 或控制字符")
    cert, key = os.path.join(tls_dir, "cert.pem"), os.path.join(tls_dir, "key.pem")
    if os.path.exists(cert) and os.path.exists(key):
        return cert, key
    openssl = shutil.which("openssl")
    if not openssl:
        raise SystemExit("没有 openssl，生成不了证书：sudo apt install openssl")
    os.makedirs(tls_dir, mode=0o700, exist_ok=True)
    subprocess.run([openssl, "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "3650", "-subj", f"/CN={cn}",
                    "-keyout", key, "-out", cert], check=True, capture_output=True)
    os.chmod(key, 0o600)
    return cert, key


def wire_pairing(robot, auth, face, api, name, sim=False):
    """长按确认键 3 s → 开 120 s 配对窗口：屏上显示配对码、证书指纹前 16 位（F1/F3 加二维码，带完整指纹）；
    窗口开着时 agent 不能拍照（防止用摄像头读屏上的码）。返回开窗口的函数。"""
    def open_pairing():
        code = auth.start_pairing(120)
        fp16 = (api.fingerprint or "")[:23]                       # 前 16 位十六进制（带冒号 23 个字符）
        fp_hex = (api.fingerprint or "").replace(":", "").lower()
        qr = f"rwc://pair?host={name}.local&port={api.port}&code={code}" + (f"&fp={fp_hex}" if fp_hex else "")
        face.show_pairing(code, fp16, 120, qr=qr)
        if sim:
            print(f"配对窗口已开 120 s：配对码 {code}", flush=True)
        elif getattr(face, "fd", 0) is None:                     # 屏不在（没插、F3 拆了屏线）：码打到系统日志
            log.warning("面部屏不在。配对码 %s（120 s 有效），证书指纹前 16 位 %s；看法：journalctl -u rwc-robotd -n 5",
                        code, fp16 or "无")
        log.info("配对窗口已开 120 s")

    robot.on_long_press = open_pairing
    robot.is_pairing = auth.pairing_open
    return open_pairing


def core_opener(where):
    """怎么连核心板：串口路径，或 tcp:主机:端口。"""
    if where.startswith("tcp:"):
        host, port = where[4:].rsplit(":", 1)
        return lambda: open_tcp(host, int(port))
    return lambda: open_serial(where)


async def amain(a):
    reg = Registry.load_dir(a.manifests or default_dir())
    sim_core = None
    if a.sim:
        from .sim.core_sim import SimCore
        sim_core = SimCore(reg)
        srv = await sim_core.serve("127.0.0.1", 0)
        port = srv.sockets[0].getsockname()[1]
        opener = lambda: open_tcp("127.0.0.1", port)  # noqa: E731
        face, cams = SimFace(a.face_type or "F0"), SimCameras(sim_core)
    else:
        opener = core_opener(a.core)
        face, cams = FaceLink(a.face_dev, a.face_type), Cameras()
    client = CoreClient(opener=opener)            # 核心板没插、断线都不退出：接口照常开，后台一直重连
    await client.start()
    state = a.state_dir
    robot = Robot(client, reg, face, cams, Audit(os.path.join(state, "audit.jsonl")), sim=a.sim, name=a.name)
    await robot.start()
    auth = Auth(os.path.join(state, "tokens.json"))
    cert = key = None
    if not a.http:
        cert, key = ensure_cert(os.path.join(state, "tls"), f"{a.name}.local")
    api = ApiServer(robot, auth, asyncio.get_running_loop(), a.bind, a.port, cert, key, allow_http_localhost=a.http).start()

    open_pairing = wire_pairing(robot, auth, face, api, a.name, sim=a.sim)
    if a.sim:
        signal.signal(signal.SIGUSR1, lambda *_: asyncio.get_running_loop().call_soon_threadsafe(open_pairing))
        if a.pair_now:
            open_pairing()
    scheme = "http" if a.http else "https"
    print(f"rwc-robotd 就绪：{scheme}://{a.bind}:{api.port}  名字 {a.name}"
          + (f"  证书指纹 {api.fingerprint[:23]}…" if api.fingerprint else "") + ("  （模拟）" if a.sim else ""), flush=True)
    try:
        await asyncio.Event().wait()
    finally:
        api.stop()
        robot.close()


def main():
    ap = argparse.ArgumentParser(description="RWC-H1A 机器人守护进程")
    ap.add_argument("--config", default=None, help="配置文件（JSON：name、face_type、port、core），默认不读")
    ap.add_argument("--core", default=None, help="核心板串口，或 tcp:主机:端口（默认 /dev/rwc-core）")
    ap.add_argument("--sim", action="store_true", help="用内置模拟核心（没有机器人也能跑）")
    ap.add_argument("--bind", default=None, help="默认 0.0.0.0；--http 时默认 127.0.0.1")
    ap.add_argument("--port", type=int, default=None, help="默认 8443")
    ap.add_argument("--http", action="store_true", help="不加密（只允许 --bind 127.0.0.1，开发用）")
    ap.add_argument("--state-dir", default=os.environ.get("RWC_STATE", "/var/lib/rwc"))
    ap.add_argument("--manifests", default=None)
    ap.add_argument("--face-dev", default="/dev/rwc-face")
    ap.add_argument("--face-type", default=None, help="F0/F1/F2/F3；不填就用屏板里记的（没记过按 F0）")
    ap.add_argument("--name", default=None, help="默认用主机名")
    ap.add_argument("--pair-now", action="store_true", help="模拟时启动就打开配对窗口")
    ap.add_argument("-v", "--verbose", action="store_true")
    a = ap.parse_args()
    cfg = {}
    if a.config and os.path.exists(a.config):
        with open(a.config, encoding="utf-8") as f:
            cfg = json.load(f)
    a.core = a.core or cfg.get("core") or "/dev/rwc-core"
    a.port = a.port or int(cfg.get("port", 8443))
    a.name = a.name or cfg.get("name") or socket.gethostname().split(".")[0]
    a.face_type = a.face_type or cfg.get("face_type")
    a.bind = a.bind or cfg.get("bind") or ("127.0.0.1" if a.http else "0.0.0.0")
    if a.http and a.bind not in ("127.0.0.1", "::1"):
        raise SystemExit("--http 只能配 --bind 127.0.0.1")
    logging.basicConfig(level=logging.DEBUG if a.verbose else logging.INFO, format="%(asctime)s %(name)s %(message)s")
    asyncio.run(amain(a))


if __name__ == "__main__":
    main()
