"""上位机（树莓派）一侧的核心协议客户端。

- 连接：真机走 USB 虚拟串口（/dev/rwc-core → /dev/ttyACM*，见 deploy/99-rwc.rules）；模拟器走 TCP。
- 握手：先 HELLO；每 250 ms 发一次 PING（v2 要求至少 500 ms 一帧）；收到“先发 HELLO”或 host_timeout 事件自动重新握手。
- 请求和应答按 ref 对应；动作的 ACTION_DONE 按 call_id 对应。
"""
from __future__ import annotations

import asyncio
import itertools
import logging
import os
import time

from .proto import frame as F
from .proto.cobs import Deframer

log = logging.getLogger("rwc.core")


class CoreError(Exception):
    def __init__(self, code, detail=""):
        super().__init__(f"{F.ERR_NAMES.get(code, code)} {detail}".strip())
        self.code = code
        self.detail = detail


class Call:
    """一次 INVOKE：ack = INVOKE_ACK 载荷；done = ACTION_DONE 载荷的 future。"""

    def __init__(self, call_id, ack, done):
        self.call_id = call_id
        self.ack = ack
        self.done = done

    @property
    def accepted(self):
        return self.ack.get("status") in ("accepted", "clamped")


async def open_tcp(host="127.0.0.1", port=7300):
    return await asyncio.open_connection(host, port)


async def open_serial(path="/dev/rwc-core"):
    """把 USB 虚拟串口当管道用（Linux）。波特率对 USB CDC 无意义，只设原始模式。"""
    import termios
    import tty
    fd = os.open(path, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
    tty.setraw(fd)
    attrs = termios.tcgetattr(fd)
    attrs[6][termios.VMIN] = 0
    attrs[6][termios.VTIME] = 0
    termios.tcsetattr(fd, termios.TCSANOW, attrs)
    loop = asyncio.get_running_loop()
    reader = asyncio.StreamReader()
    await loop.connect_read_pipe(lambda: asyncio.StreamReaderProtocol(reader), os.fdopen(fd, "rb", buffering=0, closefd=False))
    wt, wp = await loop.connect_write_pipe(asyncio.streams.FlowControlMixin, os.fdopen(os.dup(fd), "wb", buffering=0))
    writer = asyncio.StreamWriter(wt, wp, reader, loop)
    return reader, writer


class CoreClient:
    def __init__(self, reader, writer, host_name="rwc-robotd"):
        self.reader = reader
        self.writer = writer
        self.host_name = host_name
        self.seq = itertools.count(1)
        self.ids = itertools.count(1)
        self.pending = {}            # seq -> future
        self.calls = {}              # call_id -> future
        self.subs = {}               # sub_id -> callback
        self.event_cbs = []
        self.hello_cbs = []          # 重新握手后要做的事（重订阅等），async 函数
        self.hello = None
        self.state = {}              # port -> {prop: value}
        self.t_offset_us = 0         # 核心时间 - 本机时间（PING 往返估计）
        self.rtt_ms = None
        self.connected = asyncio.Event()
        self._tasks = []
        self._rehello = False
        self.closed = False

    # ------------------------------------------------------------ 基础
    async def start(self):
        self._tasks.append(asyncio.ensure_future(self._rx_loop()))
        await self._do_hello()
        self._tasks.append(asyncio.ensure_future(self._keepalive()))
        return self.hello

    async def close(self):
        self.closed = True
        for t in self._tasks:
            t.cancel()
        try:
            self.writer.close()
        except Exception:
            pass

    def _send(self, typ, payload, flags=0):
        seq = next(self.seq) & 0xFFFF
        self.writer.write(F.Frame(typ, payload, seq=seq, flags=flags).to_bytes())
        return seq

    async def request(self, typ, payload, timeout=2.0):
        seq = self._send(typ, payload)
        fut = asyncio.get_running_loop().create_future()
        self.pending[seq] = fut
        try:
            fr = await asyncio.wait_for(fut, timeout)
        finally:
            self.pending.pop(seq, None)
        if fr.type == F.ERROR:
            raise CoreError(fr.payload.get("code", F.E_INTERNAL), fr.payload.get("detail", ""))
        return fr

    async def _do_hello(self):
        fr = await self.request(F.HELLO, {"versions": F.SUPPORTED_VERSIONS, "max_frame": F.MAX_FRAME,
                                          "host": {"name": self.host_name, "version": "0.1.0"}})
        self.hello = fr.payload
        self.connected.set()
        log.info("核心握手：协议 %s，固件 %s，保护停止 %s", fr.payload.get("version"), fr.payload.get("fw"),
                 fr.payload.get("safe_stop"))
        # 重新握手后订阅要重订（核心侧订阅随链路丢失）
        return fr.payload

    async def _keepalive(self):
        while not self.closed:
            await asyncio.sleep(0.25)
            try:
                t = int(time.monotonic() * 1e6)
                fr = await self.request(F.PING, {"t_host_us": t}, timeout=1.0)
                now = int(time.monotonic() * 1e6)
                self.rtt_ms = (now - t) / 1000.0
                self.t_offset_us = fr.payload.get("t_core_us", 0) - (t + now) // 2
            except (asyncio.TimeoutError, CoreError):
                pass
            except Exception:
                if self.closed:
                    return
            if self._rehello:
                self._rehello = False
                try:
                    hello = await self._do_hello()
                    for cb in list(self.hello_cbs):
                        await cb(hello)
                except Exception as e:
                    log.warning("重新握手失败：%s", e)
                    self._rehello = True

    async def _rx_loop(self):
        dfr = Deframer()
        while not self.closed:
            data = await self.reader.read(4096)
            if not data:
                self.connected.clear()
                log.warning("核心链路断开")
                for f in list(self.pending.values()) + list(self.calls.values()):
                    if not f.done():
                        f.set_exception(CoreError(F.E_NO_MODULE, "链路断开"))
                return
            for raw in dfr.feed(data):
                try:
                    fr = F.parse(raw)
                except F.FrameError:
                    continue
                self._dispatch(fr)

    def _dispatch(self, fr):
        if fr.type == F.ERROR and fr.payload.get("code") == F.E_VERSION and self.hello is not None:
            self._rehello = True
        if fr.ref and fr.ref in self.pending and fr.type not in (F.ACTION_DONE, F.TELEMETRY, F.EVENT):
            fut = self.pending.get(fr.ref)
            if fut and not fut.done():
                fut.set_result(fr)
                return
        if fr.type == F.ACTION_DONE:
            fut = self.calls.pop(fr.payload.get("call_id"), None)
            if fut and not fut.done():
                fut.set_result(fr.payload)
            return
        if fr.type == F.TELEMETRY:
            port = fr.payload.get("port")
            self.state.setdefault(port, {}).update(fr.payload.get("values", {}))
            cb = self.subs.get(fr.payload.get("sub_id"))
            if cb:
                cb(fr.payload)
            return
        if fr.type == F.EVENT:
            ev = fr.payload
            if ev.get("event") == "host_timeout":
                self._rehello = True
            for cb in list(self.event_cbs):
                try:
                    cb(ev)
                except Exception:
                    log.exception("事件回调出错")
            return

    def on_event(self, cb):
        self.event_cbs.append(cb)

    def on_hello(self, cb):
        self.hello_cbs.append(cb)

    # ------------------------------------------------------------ 消息
    async def list_ports(self):
        return (await self.request(F.LIST_PORTS, {})).payload

    async def identity(self, port):
        """GET_IDENTITY。固件只回原始 96 字节记录，这里补上解码（模拟器两样都回）。"""
        p = dict((await self.request(F.GET_IDENTITY, {"port": port})).payload)
        if "decoded" not in p and isinstance(p.get("raw"), (bytes, bytearray)):
            from . import ident
            try:
                p["decoded"] = ident.parse_record(bytes(p["raw"]))
            except ident.IdentityError as e:
                p["decoded"] = {"error": str(e)}
        return p

    async def read(self, port, props=None, caller="human"):
        fr = await self.request(F.READ, {"port": port, "props": props or [], "caller": caller})
        vals = fr.payload.get("values", {})
        self.state.setdefault(port, {}).update(vals)
        return vals

    async def invoke(self, port, action, args=None, caller="agent", deadline_ms=None) -> Call:
        call_id = f"c-{next(self.ids)}"
        done = asyncio.get_running_loop().create_future()
        self.calls[call_id] = done
        p = {"port": port, "action": action, "args": args or {}, "caller": caller, "call_id": call_id}
        if deadline_ms:
            p["deadline_ms"] = int(deadline_ms)
        try:
            fr = await self.request(F.INVOKE, p)
        except Exception:
            self.calls.pop(call_id, None)
            raise
        ack = fr.payload
        if ack.get("status") == "rejected":
            self.calls.pop(call_id, None)
            done.set_result({"call_id": call_id, "status": "rejected", "code": ack.get("code"), "detail": ack.get("detail", "")})
        return Call(call_id, ack, done)

    async def run(self, port, action, args=None, caller="agent", timeout=30.0):
        """调用并等结束；返回 (ack, done)。"""
        c = await self.invoke(port, action, args, caller)
        done = await asyncio.wait_for(c.done, timeout)
        return c.ack, done

    async def subscribe(self, port, props=None, rate_hz=10.0, caller="human", cb=None):
        fr = await self.request(F.SUBSCRIBE, {"port": port, "props": props or [], "rate_hz": rate_hz, "caller": caller})
        sid = fr.payload["sub_id"]
        self.subs[sid] = cb
        return sid

    async def unsubscribe(self, sid):
        self.subs.pop(sid, None)
        await self.request(F.UNSUBSCRIBE, {"sub_id": sid})

    async def stop_all(self, caller="agent"):
        return (await self.request(F.STOP_ALL, {"caller": caller}, timeout=1.0)).payload

    async def limits(self, port):
        return (await self.request(F.LIMITS_GET, {"port": port})).payload

    async def limits_lower(self, port, limit_id, max_=None, min_=None, restore=False, timeout=12.0):
        p = {"port": port, "limit": limit_id, "caller": "human", "restore": restore}
        if max_ is not None:
            p["max"] = max_
        if min_ is not None:
            p["min"] = min_
        return (await self.request(F.LIMITS_LOWER, p, timeout=timeout)).payload

    async def port_ctrl(self, op, port=-1, timeout=12.0, **kw):
        p = {"op": op, "port": port, "caller": "human"}
        p.update(kw)
        return (await self.request(F.PORT_CTRL, p, timeout=timeout)).payload
