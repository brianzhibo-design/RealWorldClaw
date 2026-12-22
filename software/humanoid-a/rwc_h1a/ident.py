"""识别芯片里的 96 字节身份记录（v2 第 4.2 节；H 档 layout_ver = 0x21，见 RWC-H1A-PR-001 第 4 节）。

H 档和 v2 小接口的差别：
- 0x10/0x12 两个电流字段指 5 V 支路（上限 1200 / 1500 mA，不是 700 / 750）；
- 0x42 起 28 字节原来是厂商自定区，H 档改成固定的“H 扩展区”：口位、H 标志、12 V 电流、舵机号占用表。
"""
from __future__ import annotations

import struct

LAYOUT_V2 = 0x20
LAYOUT_H = 0x21
CLASS = {"sense": 0x01, "function": 0x02, "bridge": 0x03, "cable": 0x04, "relay": 0x05, "passive_tool": 0x06}
CLASS_NAME = {v: k for k, v in CLASS.items()}
PORT_KIND = {"neck": 1, "shoulder": 2, "waist": 3, "wrist": 4}
PORT_KIND_NAME = {v: k for k, v in PORT_KIND.items()}
HF_GUARD = 0x10                    # h_flags 位 4：底盘装了感知系统（测距、边沿检测、防撞圈）


def crc16_ccitt_false(data: bytes) -> int:
    crc = 0xFFFF
    for b in data:
        crc ^= b << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return crc


def build_record(m, serial: int = 1, hw=(1, 0), mfg_week=(26, 50), guard=True) -> bytes:
    """按清单生成身份记录（出厂写芯片用；模拟器也用它）。m：manifest.Manifest。
    guard：这台底盘装了感知系统（清单有 x_h.guard 才有意义）。没装的要写 False，核心会限速。"""
    d = m.data
    pw = d["power"]
    itf = d["interface"]
    xh = d.get("x_h", {})
    flags = 0x02                                       # bit1 需要锁定：H 型接口都有机械锁
    if itf.get("type") == "smart":
        flags |= 0x04
    if pw.get("reports_current"):
        flags |= 0x08
    hflags = 0
    if xh.get("child_ports"):
        hflags |= 0x01
    if xh.get("usb"):
        hflags |= 0x02
    if xh.get("servos"):
        hflags |= 0x04
    if xh.get("i2c") or itf.get("type") == "smart":
        hflags |= 0x08
    if xh.get("guard") and guard:
        hflags |= HF_GUARD
    mask = 0
    for s in xh.get("servos", []):
        mask |= 1 << int(s["id"])
    major, minor, patch = (int(x) for x in m.version.split("."))
    model = m.model.encode("ascii")[:16].ljust(16, b"\x00")
    rec = bytearray(96)
    struct.pack_into("<2sBBBBHHBBI", rec, 0, b"RW", LAYOUT_H, 96, CLASS[d["identity"]["class"]], flags,
                     m.vendor_id, m.product_id, hw[0], hw[1], serial)
    struct.pack_into("<HHBBBB", rec, 0x10, pw.get("v5_max_ma", 0), pw.get("v5_peak_ma", 0), min(255, pw.get("input_cap_uf", 0)),
                     0, itf.get("i2c_address", 0), 1 if itf.get("i2c_speed_khz", 100) >= 400 else 0)
    rec[0x20:0x30] = model
    rec[0x30:0x38] = m.digest
    struct.pack_into("<BBHBB", rec, 0x38, major, minor, patch, mfg_week[1], mfg_week[0])
    struct.pack_into("<BBHHI", rec, 0x42, PORT_KIND.get(xh.get("port_kind", ""), 0), hflags,
                     pw.get("v12_max_ma", 0) // 10, pw.get("v12_peak_ma", 0) // 10, mask)
    struct.pack_into("<H", rec, 0x5E, crc16_ccitt_false(bytes(rec[:0x5E])))
    return bytes(rec)


class IdentityError(ValueError):
    pass


# ------------------------------------------------------------------ H 档标定区（芯片 0x60–0x7F，RWC-H1A-PR-001 第 9 节）
CALIB_OFF = 0x60


def build_calib(load_scale=0.0, load_offset=0, zeros=(2048, 2048, 2048, 2048, 2048), grip_torque_cap=0) -> bytes:
    """出厂标定写进识别芯片：称重梁系数（N/计数、零点计数）、各舵机零位（步）、夹爪力矩上限（0.1 %）。"""
    b = bytearray(32)
    z = list(zeros) + [2048] * (5 - len(zeros))
    struct.pack_into("<fi5hH", b, 0, float(load_scale), int(load_offset), *[int(v) for v in z[:5]], int(grip_torque_cap))
    struct.pack_into("<H", b, 0x1E, crc16_ccitt_false(bytes(b[:0x1E])))
    return bytes(b)


def parse_calib(b: bytes):
    """标定区 32 字节 → dict；CRC 不对（没标定过）返回 None。"""
    if len(b) != 32 or struct.unpack_from("<H", b, 0x1E)[0] != crc16_ccitt_false(bytes(b[:0x1E])):
        return None
    scale, off, *rest = struct.unpack_from("<fi5hH", b, 0)
    return {"load_scale": scale, "load_offset": off, "zeros": list(rest[:5]), "grip_torque_cap": rest[5]}


def parse_record(rec: bytes) -> dict:
    """校验并解码（R-C12 的检查顺序）。不过就抛 IdentityError（核心回 E_ID_INVALID）。"""
    if len(rec) != 96:
        raise IdentityError("长度不是 96")
    magic, ver, length, cls, flags, vid, pid, hwM, hwm, serial = struct.unpack_from("<2sBBBBHHBBI", rec, 0)
    if magic != b"RW":
        raise IdentityError("magic 不对")
    if ver not in (LAYOUT_V2, LAYOUT_H) or length != 96:
        raise IdentityError("布局版本或长度不对")
    (crc,) = struct.unpack_from("<H", rec, 0x5E)
    if crc != crc16_ccitt_false(rec[:0x5E]):
        raise IdentityError("CRC 不对")
    if cls not in CLASS_NAME:
        raise IdentityError("class 无效")
    if vid == 0:
        raise IdentityError("厂商号 0 无效")
    v5, v5p, cap, boot, i2c, spd = struct.unpack_from("<HHBBBB", rec, 0x10)
    lim = (1200, 1500) if ver == LAYOUT_H else (700, 750)
    if v5 > lim[0] or v5p > lim[1]:
        raise IdentityError("电流字段超范围")
    out = {"layout": ver, "class": CLASS_NAME[cls], "flags": flags, "vendor_id": vid, "product_id": pid,
           "hw": f"{hwM}.{hwm}", "serial": serial, "v5_max_ma": v5, "v5_peak_ma": v5p, "input_cap_uf": cap,
           "i2c_addr": i2c, "model": rec[0x20:0x30].rstrip(b"\x00").decode("ascii", "replace"),
           "manifest_digest": rec[0x30:0x38].hex()}
    major, minor, patch, wk, yr = struct.unpack_from("<BBHBB", rec, 0x38)
    out["manifest_version"] = f"{major}.{minor}.{patch}"
    out["mfg"] = f"20{yr:02d}-W{wk:02d}"
    if ver == LAYOUT_H:
        kind, hflags, v12, v12p, mask = struct.unpack_from("<BBHHI", rec, 0x42)
        out.update({"port_kind": PORT_KIND_NAME.get(kind, "unknown"), "h_flags": hflags, "v12_max_ma": v12 * 10,
                    "v12_peak_ma": v12p * 10, "servo_ids": [i for i in range(32) if mask >> i & 1]})
    return out
