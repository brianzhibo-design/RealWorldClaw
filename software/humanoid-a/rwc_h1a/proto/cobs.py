"""COBS（Consistent Overhead Byte Stuffing）编解码。

RWC 模块标准 v2 第 8.2 节：每帧先 COBS 编码，再以 0x00 结尾；0x00 不会出现在帧内，
收端遇到 0x00 就能重新同步。
"""
from __future__ import annotations


class COBSError(ValueError):
    pass


def encode(data: bytes) -> bytes:
    """返回编码结果（不含结尾的 0x00）。"""
    out = bytearray()
    code_idx = 0
    out.append(0)          # 占位：第一个块的长度码
    code = 1
    for b in data:
        if b == 0:
            out[code_idx] = code
            code_idx = len(out)
            out.append(0)
            code = 1
        else:
            out.append(b)
            code += 1
            if code == 0xFF:
                out[code_idx] = code
                code_idx = len(out)
                out.append(0)
                code = 1
    out[code_idx] = code
    return bytes(out)


def decode(data: bytes) -> bytes:
    """data 不含结尾的 0x00。出错抛 COBSError。"""
    out = bytearray()
    i = 0
    n = len(data)
    while i < n:
        code = data[i]
        if code == 0:
            raise COBSError("帧内出现 0x00")
        i += 1
        end = i + code - 1
        if end > n:
            raise COBSError("长度码越界")
        chunk = data[i:end]
        if 0 in chunk:
            raise COBSError("帧内出现 0x00")
        out += chunk
        i = end
        if code != 0xFF and i < n:
            out.append(0)
    return bytes(out)


class Deframer:
    """把字节流切成一帧一帧（以 0x00 分隔），每帧 COBS 解码后交出。"""

    def __init__(self, max_len: int = 4096):
        self.buf = bytearray()
        self.max_len = max_len
        self.errors = 0

    def feed(self, data: bytes):
        frames = []
        for b in data:
            if b == 0:
                if self.buf:
                    try:
                        frames.append(decode(bytes(self.buf)))
                    except COBSError:
                        self.errors += 1
                    self.buf.clear()
            else:
                if len(self.buf) >= self.max_len:      # 太长：丢弃到下一个 0x00
                    self.errors += 1
                    self.buf.clear()
                self.buf.append(b)
        return frames
