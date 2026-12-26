"""最小 MP4（ISO BMFF）容器探测：只读盒子结构，不解码画面，不依赖 ffmpeg。

读取第一条视频轨的：宽、高、编码四字符码、采样（帧）数、时长、标称帧率。
只解析 moov，不读 mdat，所以对大文件也只有很小的 IO。
"""

from __future__ import annotations

import struct
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import BinaryIO, Iterator, Optional

_CONTAINERS = {b"moov", b"trak", b"mdia", b"minf", b"stbl"}
_MAX_MOOV_BYTES = 256 * 1024 * 1024


class Mp4Error(ValueError):
    """文件不是可识别的 MP4，或缺少视频轨。"""


@dataclass
class VideoInfo:
    width: int
    height: int
    codec: str
    frame_count: int
    duration_s: float
    fps: float
    has_audio: bool = False

    def to_dict(self) -> dict:
        return asdict(self)


def _top_level_boxes(f: BinaryIO, file_size: int) -> Iterator[tuple[bytes, int, int]]:
    """遍历顶层盒子，产出 (类型, 负载起点, 负载长度)。"""
    pos = 0
    while pos + 8 <= file_size:
        f.seek(pos)
        header = f.read(8)
        if len(header) < 8:
            return
        size, box_type = struct.unpack(">I4s", header)
        header_len = 8
        if size == 1:
            ext = f.read(8)
            if len(ext) < 8:
                return
            size = struct.unpack(">Q", ext)[0]
            header_len = 16
        elif size == 0:
            size = file_size - pos
        if size < header_len:
            raise Mp4Error("corrupt box size")
        yield box_type, pos + header_len, size - header_len
        pos += size


def _child_boxes(buf: bytes, start: int, end: int) -> Iterator[tuple[bytes, int, int]]:
    pos = start
    while pos + 8 <= end:
        size, box_type = struct.unpack_from(">I4s", buf, pos)
        header_len = 8
        if size == 1:
            if pos + 16 > end:
                return
            size = struct.unpack_from(">Q", buf, pos + 8)[0]
            header_len = 16
        elif size == 0:
            size = end - pos
        if size < header_len or pos + size > end:
            raise Mp4Error("corrupt child box")
        yield box_type, pos + header_len, pos + size
        pos += size


def _find(buf: bytes, start: int, end: int, box_type: bytes) -> Optional[tuple[int, int]]:
    for t, s, e in _child_boxes(buf, start, end):
        if t == box_type:
            return s, e
    return None


def _handler_type(buf: bytes, start: int, end: int) -> bytes:
    mdia = _find(buf, start, end, b"mdia")
    hdlr = _find(buf, *mdia, b"hdlr") if mdia else None
    return buf[hdlr[0] + 8 : hdlr[0] + 12] if hdlr else b""


def _parse_trak(buf: bytes, start: int, end: int) -> Optional[VideoInfo]:
    mdia = _find(buf, start, end, b"mdia")
    if not mdia:
        return None
    hdlr = _find(buf, *mdia, b"hdlr")
    if not hdlr or buf[hdlr[0] + 8 : hdlr[0] + 12] != b"vide":
        return None

    mdhd = _find(buf, *mdia, b"mdhd")
    if not mdhd:
        raise Mp4Error("video track without mdhd")
    version = buf[mdhd[0]]
    if version == 1:
        timescale, duration = struct.unpack_from(">IQ", buf, mdhd[0] + 20)
    else:
        timescale, duration = struct.unpack_from(">II", buf, mdhd[0] + 12)
    if timescale == 0:
        raise Mp4Error("zero timescale")

    minf = _find(buf, *mdia, b"minf")
    stbl = _find(buf, *minf, b"stbl") if minf else None
    if not stbl:
        raise Mp4Error("video track without stbl")

    stsd = _find(buf, *stbl, b"stsd")
    if not stsd:
        raise Mp4Error("video track without stsd")
    # FullBox(4) + entry_count(4)，随后是第一个采样描述：size(4) type(4) ...
    entry = stsd[0] + 8
    codec = buf[entry + 4 : entry + 8].decode("latin-1").strip()
    # VisualSampleEntry：8 字节盒头 + 6 保留 + 2 引用下标 + 16 预留 后是宽高
    width, height = struct.unpack_from(">HH", buf, entry + 32)

    frame_count = 0
    stsz = _find(buf, *stbl, b"stsz")
    if stsz:
        frame_count = struct.unpack_from(">I", buf, stsz[0] + 8)[0]
    stts = _find(buf, *stbl, b"stts")
    stts_count = 0
    stts_ticks = 0
    if stts:
        n = struct.unpack_from(">I", buf, stts[0] + 4)[0]
        for i in range(n):
            count, delta = struct.unpack_from(">II", buf, stts[0] + 8 + i * 8)
            stts_count += count
            stts_ticks += count * delta
    if not frame_count:
        frame_count = stts_count
    if not duration and stts_ticks:
        duration = stts_ticks

    duration_s = duration / timescale
    fps = (stts_count * timescale / stts_ticks) if stts_ticks else (frame_count / duration_s if duration_s else 0.0)
    return VideoInfo(width=width, height=height, codec=codec, frame_count=frame_count,
                     duration_s=duration_s, fps=fps)


def probe_mp4(path: str | Path) -> VideoInfo:
    """返回第一条视频轨的信息；不是 MP4 或没有视频轨时抛 Mp4Error。"""
    path = Path(path)
    file_size = path.stat().st_size
    try:
        with path.open("rb") as f:
            seen_ftyp = False
            for box_type, payload_start, payload_len in _top_level_boxes(f, file_size):
                if box_type == b"ftyp":
                    seen_ftyp = True
                if box_type != b"moov":
                    continue
                if payload_len > _MAX_MOOV_BYTES:
                    raise Mp4Error("moov box too large")
                f.seek(payload_start)
                moov = f.read(payload_len)
                video: Optional[VideoInfo] = None
                has_audio = False
                for t, s, e in _child_boxes(moov, 0, len(moov)):
                    if t != b"trak":
                        continue
                    if _handler_type(moov, s, e) == b"soun":
                        has_audio = True
                    elif video is None:
                        video = _parse_trak(moov, s, e)
                if video is None:
                    raise Mp4Error("no video track")
                video.has_audio = has_audio
                return video
            raise Mp4Error("no moov box" if seen_ftyp else "not an MP4 file")
    except struct.error as exc:
        raise Mp4Error(f"truncated MP4 structure: {exc}") from exc


# ─── 写出一个“结构合法但画面不可解码”的占位 MP4（合成数据和测试用） ───────────


def _box(box_type: bytes, payload: bytes) -> bytes:
    return struct.pack(">I4s", 8 + len(payload), box_type) + payload


def _full(box_type: bytes, payload: bytes, version: int = 0, flags: int = 0) -> bytes:
    return _box(box_type, struct.pack(">I", (version << 24) | flags) + payload)


def write_stub_mp4(path: str | Path, *, width: int, height: int, fps: int, frame_count: int,
                   seed: int = 0, codec: bytes = b"avc1") -> None:
    """写一个只含容器结构的 MP4：帧数、分辨率、帧率可被 probe_mp4 读出，但 mdat 是伪数据。

    仅用于合成采集包；真实设备产出的是可解码视频。
    """
    sample_size = 16
    timescale = fps * 1000
    delta = 1000
    duration = frame_count * delta
    # mdat：每帧 16 字节，内容随 seed 和帧号变化，保证不同合成包的视频哈希不同
    mdat_payload = b"".join(struct.pack(">QQ", seed & 0xFFFFFFFFFFFFFFFF, i) for i in range(frame_count))

    ftyp = _box(b"ftyp", b"isom" + struct.pack(">I", 0x200) + b"isomiso2mp41")
    mvhd = _full(b"mvhd", struct.pack(">IIII", 0, 0, timescale, duration) + struct.pack(">IH", 0x00010000, 0x0100)
                 + b"\x00" * 10 + struct.pack(">9I", 0x10000, 0, 0, 0, 0x10000, 0, 0, 0, 0x40000000)
                 + b"\x00" * 24 + struct.pack(">I", 2))
    tkhd = _full(b"tkhd", struct.pack(">IIIII", 0, 0, 1, 0, duration) + b"\x00" * 8 + struct.pack(">HHHH", 0, 0, 0, 0)
                 + struct.pack(">9I", 0x10000, 0, 0, 0, 0x10000, 0, 0, 0, 0x40000000)
                 + struct.pack(">II", width << 16, height << 16), flags=3)
    mdhd = _full(b"mdhd", struct.pack(">IIIIHH", 0, 0, timescale, duration, 0x55C4, 0))
    hdlr = _full(b"hdlr", struct.pack(">I4s", 0, b"vide") + b"\x00" * 12 + b"VideoHandler\x00")
    visual_entry = (b"\x00" * 6 + struct.pack(">H", 1) + b"\x00" * 16 + struct.pack(">HH", width, height)
                    + struct.pack(">II", 0x00480000, 0x00480000) + struct.pack(">IH", 0, 1) + b"\x00" * 32
                    + struct.pack(">Hh", 0x18, -1))
    stsd = _full(b"stsd", struct.pack(">I", 1) + _box(codec, visual_entry))
    stts = _full(b"stts", struct.pack(">III", 1, frame_count, delta))
    stsc = _full(b"stsc", struct.pack(">IIII", 1, 1, frame_count, 1))
    stsz = _full(b"stsz", struct.pack(">II", sample_size, frame_count))

    def build_moov(chunk_offset: int) -> bytes:
        stco = _full(b"stco", struct.pack(">II", 1, chunk_offset))
        stbl = _box(b"stbl", stsd + stts + stsc + stsz + stco)
        dinf = _box(b"dinf", _full(b"dref", struct.pack(">I", 1) + _full(b"url ", b"", flags=1)))
        minf = _box(b"minf", _full(b"vmhd", b"\x00" * 8, flags=1) + dinf + stbl)
        mdia = _box(b"mdia", mdhd + hdlr + minf)
        return _box(b"moov", mvhd + _box(b"trak", tkhd + mdia))

    moov = build_moov(0)
    moov = build_moov(len(ftyp) + len(moov) + 8)
    Path(path).write_bytes(ftyp + moov + _box(b"mdat", mdat_payload))
