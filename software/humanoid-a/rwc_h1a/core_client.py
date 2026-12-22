"""上位机（树莓派）一侧的核心协议客户端。

- 连接：真机走 USB 虚拟串口（/dev/rwc-core → /dev/ttyACM*，见 deploy/99-rwc.rules）；模拟器走 TCP。
- 握手：先 HELLO；每 250 ms 发一次 PING（v2 要求至少 500 ms 一帧）；收到“先发 HELLO”或 host_timeout 事件自动重新握手。
- 断线：给了 opener（守护进程就是）就自己重新打开链路、重新握手，直到连上；断线期间的调用马上报 LinkDown。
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


class LinkDown(CoreError):
    """和核心板的链路断着（USB 线松了、核心板没电或在重启）。"""

    def __init__(self, detail="链路断开"):
        super().__init__(F.E_NO_MODULE, detail)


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


class _SerialWriter(asyncio.StreamWriter):
    """串口的读和写是两个管道：关的时候一起、马上关（不等没发完的字节），断线重连才不漏文件句柄。"""

    def __init__(self, transport, protocol, reader, loop, read_transport):
        super().__init__(transport, protocol, reader, loop)
        self._read_transport = read_transport

    def close(self):
        self._read_transport.close()
        self.transport.abort()


async def open_serial(path="/dev/rwc-core"):
    """把 USB 虚拟串口当管道用（Linux）。波特率对 USB CDC 无意义，只设原始模式。"""
    import termios
    import tty
    fd = os.open(path, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
    try:
        tty.setraw(fd)
        attrs = termios.tcgetattr(fd)
        attrs[6][termios.VMIN] = 1              # 没数据时 read 报“再试”，不返回空：空只表示设备没了
        attrs[6][termios.VTIME] = 0
        termios.tcsetattr(fd, termios.TCSANOW, attrs)
        fd_w = os.dup(fd)
    except BaseException:
        os.close(fd)
        raise
    loop = asyncio.get_running_loop()
    reader = asyncio.StreamReader()
    rt, _ = await loop.connect_read_pipe(lambda: asyncio.StreamReaderProtocol(reader), os.fdopen(fd, "rb", buffering=0))
    wt, wp = await loop.connect_write_pipe(asyncio.streams.FlowControlMixin, os.fdopen(fd_w, "wb", buffering=0))
    return reader, _SerialWriter(wt, wp, reader, loop, rt)


class CoreClient:
    PING_MISS_MAX = 3                # 连续这么多次 PING 没回音，就当链路断了，重新打开

    def __init__(self, reader=None, writer=None, host_name="rwc-robotd", opener=None):
        """reader、writer：已经打开的链路，断了不重连（测试、一次性脚本）。
        opener：怎么打开链路（异步函数，返回 reader、writer）；给了它就断线自动重连（守护进程）。"""
        self.reader = reader
        self.writer = writer
        self.opener = opener
        self.up = writer is not None
        self.host_name = host_name
        self.seq = itertools.count(1)
        self.ids = itertools.count(1)
        self.pending = {}            # seq -> future
        self.calls = {}              # call_id -> future
        self.subs = {}               # sub_id -> callback
        self.event_cbs = []
        self.hello_cbs = []          # 重新握手后要做的事（重订阅等），async 函数
        self.down_cbs = []           # 链路断开时要做的事
        self.hello = None
        self.state = {}              # port -> {prop: value}
        self.t_offset_us = 0         # 核心时间 - 本机时间（PING 往返估计）
        self.rtt_ms = None
        self.connected = asyncio.Event()
        self._tasks = []
        self._rehello = False
        self._hs = asyncio.Lock()    # 正在握手并停掉旧动作：新动作要等它做完，否则会被一起停掉
        self.closed = False

    # ------------------------------------------------------------ 基础
    @property
    def ready(self):
        """链路通，而且握过手。"""
        return self.up and self.connected.is_set()

    async def start(self, wait_s=3.0):
        """握手后返回。给了 opener 时最多等 wait_s 秒：还没连上也返回（None），后台接着试。"""
        if self.opener is None:
            self._tasks.append(asyncio.ensure_future(self._rx_loop()))
            await self._do_hello()
            self._tasks.append(asyncio.ensure_future(self._keepalive()))
            return self.hello
        self._tasks.append(asyncio.ensure_future(self._stay_connected()))
        try:
            await asyncio.wait_for(self.connected.wait(), wait_s)
        except asyncio.TimeoutError:
            log.warning("核心板还没连上：后台接着试")
        return self.hello

    async def close(self):
        self.closed = True
        for t in self._tasks:
            t.cancel()
        self._close_writer()

    def _close_writer(self):
        w, self.writer = self.writer, None
        if w is not None:
            try:
                w.close()
            except Exception:
                pass

    async def _stay_connected(self):
        """一直保持和核心板的链路：断了就关掉旧的、重新打开、重新握手；连不上时隔 0.5、1、2、4、5、5… 秒再试。"""
        delay, told = 0.5, False
        while not self.closed:
            tasks = []
            try:
                self.reader, self.writer = await asyncio.wait_for(self.opener(), 5.0)
                self.up, self._rehello = True, False
                rx = asyncio.ensure_future(self._rx_loop())
                tasks.append(rx)
                async with self._hs:
                    hello = await self._do_hello()
                    await self.stop_all()                # 上一段链路里没做完的动作，这边已经不知道做到哪了：先停
                delay, told = 0.5, False
                tasks.append(asyncio.ensure_future(self._keepalive()))
                await self._run_hello_cbs(hello)
                await rx
            except (OSError, asyncio.TimeoutError, CoreError) as e:
                if not told:
                    log.warning("核心板连不上（%s）：后台接着试", e or type(e).__name__)
                    told = True
            except Exception:
                log.exception("核心板链路出错：后台接着试")
            finally:
                for t in tasks:
                    t.cancel()
                self._link_lost()
                self._close_writer()
            await asyncio.sleep(delay)
            delay = min(delay * 2.0, 5.0)

    async def _run_hello_cbs(self, hello):
        for cb in list(self.hello_cbs):
            try:
                await cb(hello)
            except (CoreError, asyncio.TimeoutError) as e:
                log.warning("重新握手后的刷新没做完：%s", e or type(e).__name__)

    def _link_lost(self):
        """链路断了：在等的请求和动作马上报错，不让调用方干等；缓存的状态作废。"""
        if not self.up:
            return
        self.up = False
        self.connected.clear()
        log.warning("核心链路断开")
        for f in self.pending.values():
            if not f.done():
                f.set_exception(LinkDown())
        self._drop_calls("链路断开")
        self.subs.clear()
        self.state.clear()
        for cb in [] if self.closed else list(self.down_cbs):
            try:
                cb()
            except Exception:
                log.exception("断线回调出错")

    def _drop_calls(self, why, ids=None):
        """这些动作（默认全部）的结果不会来了：报错。"""
        for cid in list(self.calls) if ids is None else ids:
            f = self.calls.pop(cid, None)
            if f is not None and not f.done():
                f.set_exception(LinkDown(why))
                f.exception()                                # 没人在等的（调用方已超时）不再打印“异常没人取”

    def _next_seq(self):
        """报文号 1–65535 循环。0 留给“不是应答”（ref = 0），拿它当请求号就收不到应答；还在等应答的号也跳过。"""
        while True:
            seq = next(self.seq) & 0xFFFF
            if seq and seq not in self.pending:
                return seq

    def _send(self, typ, payload, flags=0):
        if not self.up or self.writer is None:
            raise LinkDown()
        seq = self._next_seq()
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
        self.connected.set()
        log.info("核心握手：协议 %s，固件 %s，保护停止 %s", fr.payload.get("version"), fr.payload.get("fw"),
                 fr.payload.get("safe_stop"))
        # 重新握手后订阅要重订（核心侧订阅随链路丢失）
        return fr.payload

    async def _keepalive(self):
        missed = 0
        while not self.closed:
            await asyncio.sleep(0.25)
            try:
                t = int(time.monotonic() * 1e6)
                fr = await self.request(F.PING, {"t_host_us": t}, timeout=1.0)
                now = int(time.monotonic() * 1e6)
                self.rtt_ms = (now - t) / 1000.0
                self.t_offset_us = fr.payload.get("t_core_us", 0) - (t + now) // 2
                missed = 0
            except asyncio.TimeoutError:
                missed += 1
                if self.opener is not None and missed >= self.PING_MISS_MAX:
                    log.warning("核心板连续 %d 次没回 PING：重新打开链路", missed)
                    self._link_lost()
                    self._close_writer()                     # 读的一头随之结束，_stay_connected 接手
                    return
            except CoreError:
                missed = 0
            except Exception:
                if self.closed:
                    return
            if self._rehello:
                self._rehello = False
                try:
                    old = list(self.calls)
                    async with self._hs:
                        hello = await self._do_hello()
                        await self.stop_all()                # 同重新连上时：旧动作先停；失联期间插上的模块也要这样才会上力
                    self._drop_calls("核心板重新握手（多半是重启过），之前的动作等不到结果", old)
                    await self._run_hello_cbs(hello)
                except Exception as e:
                    log.warning("重新握手失败：%s", e)
                    self._rehello = True

    async def _rx_loop(self):
        dfr = Deframer()
        while not self.closed:
            try:
                data = await self.reader.read(4096)
            except OSError:                                  # USB 拔掉时串口报 EIO
                data = b""
            if not data:
                self._link_lost()
                return
            for raw in dfr.feed(data):
                try:
                    fr = F.parse(raw)
                except F.FrameError:
                    continue
                self._dispatch(fr)

    def _dispatch(self, fr):
        if fr.type == F.HELLO_ACK:                           # 在这里就记下：紧跟着补发的旧事件要拿它的时间来比
            self.hello = fr.payload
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
            if ev.get("event") == "host_timeout" and ev.get("t_us", 0) >= (self.hello or {}).get("t_us", 0):
                self._rehello = True                         # 早于这次握手的是断线期间攒下补发的：已经握过手，不用再来一遍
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

    def on_down(self, cb):
        self.down_cbs.append(cb)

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
        async with self._hs:
            pass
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
