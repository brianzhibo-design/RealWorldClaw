"""MessagePack 的一个子集（不依赖第三方库）。

载荷是“键为短字符串的映射”（v2 第 8.2 节）。这里支持 nil、bool、整数、浮点、字符串、
二进制、数组、映射，够协议用。装了官方 msgpack 库也可以直接替换，编码结果兼容。
浮点一律按 float64 发（0xcb），收时 float32（0xca）、float64 都认。
"""
from __future__ import annotations

import struct


class PackError(ValueError):
    pass


def packb(obj) -> bytes:
    out = bytearray()
    _pack(obj, out, 0)
    return bytes(out)


def _pack(o, out: bytearray, depth: int):
    if depth > 32:
        raise PackError("嵌套太深")
    if o is None:
        out.append(0xC0)
    elif o is True:
        out.append(0xC3)
    elif o is False:
        out.append(0xC2)
    elif isinstance(o, int):
        if 0 <= o <= 0x7F:
            out.append(o)
        elif -32 <= o < 0:
            out.append(o & 0xFF)
        elif 0 <= o <= 0xFF:
            out += b"\xcc" + struct.pack(">B", o)
        elif 0 <= o <= 0xFFFF:
            out += b"\xcd" + struct.pack(">H", o)
        elif 0 <= o <= 0xFFFFFFFF:
            out += b"\xce" + struct.pack(">I", o)
        elif 0 <= o <= 0xFFFFFFFFFFFFFFFF:
            out += b"\xcf" + struct.pack(">Q", o)
        elif -0x80 <= o < 0:
            out += b"\xd0" + struct.pack(">b", o)
        elif -0x8000 <= o < 0:
            out += b"\xd1" + struct.pack(">h", o)
        elif -0x80000000 <= o < 0:
            out += b"\xd2" + struct.pack(">i", o)
        elif -0x8000000000000000 <= o < 0:
            out += b"\xd3" + struct.pack(">q", o)
        else:
            raise PackError("整数超出 64 位")
    elif isinstance(o, float):
        out += b"\xcb" + struct.pack(">d", o)
    elif isinstance(o, str):
        b = o.encode("utf-8")
        n = len(b)
        if n <= 31:
            out.append(0xA0 | n)
        elif n <= 0xFF:
            out += b"\xd9" + struct.pack(">B", n)
        elif n <= 0xFFFF:
            out += b"\xda" + struct.pack(">H", n)
        else:
            out += b"\xdb" + struct.pack(">I", n)
        out += b
    elif isinstance(o, (bytes, bytearray, memoryview)):
        b = bytes(o)
        n = len(b)
        if n <= 0xFF:
            out += b"\xc4" + struct.pack(">B", n)
        elif n <= 0xFFFF:
            out += b"\xc5" + struct.pack(">H", n)
        else:
            out += b"\xc6" + struct.pack(">I", n)
        out += b
    elif isinstance(o, (list, tuple)):
        n = len(o)
        if n <= 15:
            out.append(0x90 | n)
        elif n <= 0xFFFF:
            out += b"\xdc" + struct.pack(">H", n)
        else:
            out += b"\xdd" + struct.pack(">I", n)
        for x in o:
            _pack(x, out, depth + 1)
    elif isinstance(o, dict):
        n = len(o)
        if n <= 15:
            out.append(0x80 | n)
        elif n <= 0xFFFF:
            out += b"\xde" + struct.pack(">H", n)
        else:
            out += b"\xdf" + struct.pack(">I", n)
        for k, v in o.items():
            _pack(k, out, depth + 1)
            _pack(v, out, depth + 1)
    else:
        raise PackError(f"不支持的类型 {type(o).__name__}")


def _utf8(raw):
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError as e:
        raise PackError(f"字符串不是合法 UTF-8（第 {e.start} 字节）") from None


def unpackb(data: bytes):
    obj, i = _unpack(memoryview(bytes(data)), 0, 0)
    if i != len(data):
        raise PackError("末尾有多余字节")
    return obj


def _need(d, i, n):
    if i + n > len(d):
        raise PackError("数据截断")


def _unpack(d, i, depth):
    if depth > 32:
        raise PackError("嵌套太深")
    _need(d, i, 1)
    t = d[i]
    i += 1
    if t <= 0x7F:
        return t, i
    if t >= 0xE0:
        return t - 0x100, i
    if 0x80 <= t <= 0x8F:
        return _map(d, i, t & 0x0F, depth)
    if 0x90 <= t <= 0x9F:
        return _arr(d, i, t & 0x0F, depth)
    if 0xA0 <= t <= 0xBF:
        n = t & 0x1F
        _need(d, i, n)
        return _utf8(bytes(d[i:i + n])), i + n
    if t == 0xC0:
        return None, i
    if t == 0xC2:
        return False, i
    if t == 0xC3:
        return True, i
    fixed = {0xCC: ">B", 0xCD: ">H", 0xCE: ">I", 0xCF: ">Q", 0xD0: ">b", 0xD1: ">h", 0xD2: ">i", 0xD3: ">q",
             0xCA: ">f", 0xCB: ">d"}
    if t in fixed:
        fmt = fixed[t]
        n = struct.calcsize(fmt)
        _need(d, i, n)
        return struct.unpack(fmt, d[i:i + n])[0], i + n
    if t in (0xD9, 0xDA, 0xDB, 0xC4, 0xC5, 0xC6):
        fmt = {0xD9: ">B", 0xDA: ">H", 0xDB: ">I", 0xC4: ">B", 0xC5: ">H", 0xC6: ">I"}[t]
        k = struct.calcsize(fmt)
        _need(d, i, k)
        n = struct.unpack(fmt, d[i:i + k])[0]
        i += k
        _need(d, i, n)
        raw = bytes(d[i:i + n])
        return (_utf8(raw) if t in (0xD9, 0xDA, 0xDB) else raw), i + n
    if t in (0xDC, 0xDD):
        fmt = ">H" if t == 0xDC else ">I"
        k = struct.calcsize(fmt)
        _need(d, i, k)
        n = struct.unpack(fmt, d[i:i + k])[0]
        return _arr(d, i + k, n, depth)
    if t in (0xDE, 0xDF):
        fmt = ">H" if t == 0xDE else ">I"
        k = struct.calcsize(fmt)
        _need(d, i, k)
        n = struct.unpack(fmt, d[i:i + k])[0]
        return _map(d, i + k, n, depth)
    raise PackError(f"不支持的类型码 0x{t:02x}")


def _arr(d, i, n, depth):
    if n > len(d):
        raise PackError("数组长度不合理")
    out = []
    for _ in range(n):
        v, i = _unpack(d, i, depth + 1)
        out.append(v)
    return out, i


def _map(d, i, n, depth):
    if n > len(d):
        raise PackError("映射长度不合理")
    out = {}
    for _ in range(n):
        k, i = _unpack(d, i, depth + 1)
        v, i = _unpack(d, i, depth + 1)
        if not isinstance(k, (str, int)):
            raise PackError("映射键必须是字符串或整数")
        out[k] = v
    return out, i
