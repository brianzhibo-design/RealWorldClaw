"""核心与上位机之间的帧（RWC 模块标准 v2 第 8.2 节，H 档按 RWC-H1A-PR-001 第 7 节补充）。

解码后的帧：
  ver(1) type(1) flags(1) seq(2) ref(2) len(2) payload(len) crc32(4)
多字节字段一律小端。payload 是 MessagePack 映射。crc32 覆盖 ver 到 payload 末尾，
算法同 zlib（多项式 0x04C11DB7，反射，初值、结果异或 0xFFFFFFFF）。
"""
from __future__ import annotations

import struct
import zlib
from dataclasses import dataclass, field

from . import cobs, mpack

PROTO_MAJOR = 0x02
SUPPORTED_VERSIONS = ["2.1", "2.0"]       # 2.1 = 2.0 + H 档补充（UNSUBSCRIBE、STOP_ALL、子口）
MAX_FRAME = 1024                          # 单帧解码后上限（v2 第 8.2 节）
HDR = struct.Struct("<BBBHHH")            # ver type flags seq ref len

# flags
F_ACK_REQ = 0x01
F_MORE = 0x02
F_FINAL = 0x04

# 消息类型（v2 第 8.3 节；0x27、0x28 是 H 档补充）
HELLO, HELLO_ACK, PING, PONG = 0x01, 0x02, 0x03, 0x04
LIST_PORTS, PORTS, GET_IDENTITY, IDENTITY, PUT_MANIFEST, MANIFEST_ACK = 0x10, 0x11, 0x12, 0x13, 0x14, 0x15
READ, READ_RESULT, INVOKE, INVOKE_ACK, ACTION_DONE, SUBSCRIBE, SUB_ACK = 0x20, 0x21, 0x22, 0x23, 0x24, 0x25, 0x26
UNSUBSCRIBE, STOP_ALL = 0x27, 0x28
TELEMETRY, EVENT = 0x30, 0x31
PORT_CTRL = 0x40
LIMITS_GET, LIMITS, LIMITS_LOWER = 0x50, 0x51, 0x52
FW_BEGIN, FW_DATA, FW_END = 0x60, 0x61, 0x62
ERROR = 0x7E

NAMES = {v: k for k, v in dict(
    HELLO=HELLO, HELLO_ACK=HELLO_ACK, PING=PING, PONG=PONG, LIST_PORTS=LIST_PORTS, PORTS=PORTS,
    GET_IDENTITY=GET_IDENTITY, IDENTITY=IDENTITY, PUT_MANIFEST=PUT_MANIFEST, MANIFEST_ACK=MANIFEST_ACK,
    READ=READ, READ_RESULT=READ_RESULT, INVOKE=INVOKE, INVOKE_ACK=INVOKE_ACK, ACTION_DONE=ACTION_DONE,
    SUBSCRIBE=SUBSCRIBE, SUB_ACK=SUB_ACK, UNSUBSCRIBE=UNSUBSCRIBE, STOP_ALL=STOP_ALL,
    TELEMETRY=TELEMETRY, EVENT=EVENT, PORT_CTRL=PORT_CTRL, LIMITS_GET=LIMITS_GET, LIMITS=LIMITS,
    LIMITS_LOWER=LIMITS_LOWER, FW_BEGIN=FW_BEGIN, FW_DATA=FW_DATA, FW_END=FW_END, ERROR=ERROR).items()}

# 错误码（v2 第 8.5 节）
OK, E_FRAME, E_VERSION, E_UNSUPPORTED, E_PAYLOAD, E_NO_PORT, E_NO_MODULE, E_NOT_READY = 0, 1, 2, 3, 4, 5, 6, 7
E_UNKNOWN_ITEM, E_PERMISSION, W_CLAMPED, E_LIMIT, E_BUSY, E_TIMEOUT, E_BUS, E_BUDGET = 8, 9, 10, 11, 12, 13, 14, 15
E_OVERCURRENT, E_ID_INVALID, E_MANIFEST_MISSING, E_MANIFEST_MISMATCH, E_SAFE_STOP, E_CONFIRM = 16, 17, 18, 19, 20, 21
E_RESOURCE, E_INTERNAL, E_BLOCKED = 22, 23, 24
ERR_NAMES = {0: "OK", 1: "E_FRAME", 2: "E_VERSION", 3: "E_UNSUPPORTED", 4: "E_PAYLOAD", 5: "E_NO_PORT",
             6: "E_NO_MODULE", 7: "E_NOT_READY", 8: "E_UNKNOWN_ITEM", 9: "E_PERMISSION", 10: "W_CLAMPED",
             11: "E_LIMIT", 12: "E_BUSY", 13: "E_TIMEOUT", 14: "E_BUS", 15: "E_BUDGET", 16: "E_OVERCURRENT",
             17: "E_ID_INVALID", 18: "E_MANIFEST_MISSING", 19: "E_MANIFEST_MISMATCH", 20: "E_SAFE_STOP",
             21: "E_CONFIRM", 22: "E_RESOURCE", 23: "E_INTERNAL", 24: "E_BLOCKED"}


class FrameError(ValueError):
    pass


@dataclass
class Frame:
    type: int
    payload: dict = field(default_factory=dict)
    seq: int = 0
    ref: int = 0
    flags: int = 0
    ver: int = PROTO_MAJOR

    @property
    def name(self) -> str:
        return NAMES.get(self.type, f"0x{self.type:02x}")

    def to_bytes(self) -> bytes:
        """完整的线上字节：COBS 编码 + 结尾 0x00。"""
        body = mpack.packb(self.payload)
        raw = HDR.pack(self.ver, self.type, self.flags, self.seq & 0xFFFF, self.ref & 0xFFFF, len(body)) + body
        raw += struct.pack("<I", zlib.crc32(raw) & 0xFFFFFFFF)
        if len(raw) > MAX_FRAME:
            raise FrameError(f"帧长 {len(raw)} 超过 {MAX_FRAME}，要分片")
        return cobs.encode(raw) + b"\x00"


def parse(raw: bytes) -> Frame:
    """raw：COBS 解码后的一帧。校验失败抛 FrameError（收端只计数，不回应答，见 E_FRAME）。"""
    if len(raw) < HDR.size + 4:
        raise FrameError("帧太短")
    ver, typ, flags, seq, ref, n = HDR.unpack_from(raw, 0)
    if HDR.size + n + 4 != len(raw):
        raise FrameError("长度不符")
    (crc,) = struct.unpack_from("<I", raw, HDR.size + n)
    if zlib.crc32(raw[:HDR.size + n]) & 0xFFFFFFFF != crc:
        raise FrameError("CRC 错")
    try:
        payload = mpack.unpackb(raw[HDR.size:HDR.size + n]) if n else {}
    except mpack.PackError as e:
        raise FrameError(f"载荷解码失败：{e}") from e
    if not isinstance(payload, dict):
        raise FrameError("载荷不是映射")
    return Frame(typ, payload, seq, ref, flags, ver)


def fragments(typ: int, payload_key: str, blob: bytes, extra: dict, seq: int, chunk: int = 800):
    """把大块数据（清单、固件）切成多帧：同一 seq，载荷带 frag 序号，最后一帧不置 F_MORE。"""
    parts = [blob[i:i + chunk] for i in range(0, len(blob), chunk)] or [b""]
    out = []
    for k, part in enumerate(parts):
        p = dict(extra)
        p["frag"] = k
        p[payload_key] = part
        out.append(Frame(typ, p, seq=seq, flags=(F_MORE if k < len(parts) - 1 else 0)))
    return out
