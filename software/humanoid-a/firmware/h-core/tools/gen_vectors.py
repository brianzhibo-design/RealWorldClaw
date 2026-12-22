"""用上位机的 Python 实现生成对照向量（test/vectors.hpp）：固件的编码、分帧、校验、参数检查必须和它逐字节一致。

用法：python3 -I tools/gen_vectors.py
"""
import math
import os
import random
import struct
import sys
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, ROOT)

from rwc_h1a import guard, ident  # noqa: E402
from rwc_h1a.manifest import Registry, default_dir  # noqa: E402
from rwc_h1a.proto import cobs, mpack  # noqa: E402
from rwc_h1a.proto import frame as F  # noqa: E402

OUT = os.path.join(HERE, "..", "test", "vectors.hpp")


def carr(b: bytes) -> str:
    if not b:
        return "{0}"
    return "{" + ",".join(f"0x{x:02x}" for x in b) + "}"


def cstr(s: str) -> str:
    return '"' + "".join(c if c not in '\\"' else "\\" + c for c in s) + '"'


def writer_calls(o, out):
    """Python 对象 → 固件 mp::Writer 的调用序列（对象按插入顺序）。"""
    if o is None:
        out.append("w.nil();")
    elif o is True or o is False:
        out.append(f"w.boolean({'true' if o else 'false'});")
    elif isinstance(o, int):
        out.append(f"w.i64({o}LL);" if o != -(2 ** 63) else "w.i64(INT64_MIN);")
    elif isinstance(o, float):
        out.append(f"w.f64({o!r});" if math.isfinite(o) else
                   ("w.f64(HUGE_VAL);" if o > 0 else "w.f64(-HUGE_VAL);"))
    elif isinstance(o, str):
        b = o.encode("utf-8")
        out.append(f"w.str(reinterpret_cast<const char*>(std::array<uint8_t, {len(b) + 1}>{carr(b + bytes(1))}.data()), {len(b)});")
    elif isinstance(o, (bytes, bytearray)):
        out.append(f"w.bin(std::array<uint8_t, {max(1, len(o))}>{carr(bytes(o))}.data(), {len(o)});")
    elif isinstance(o, list):
        out.append(f"w.arr({len(o)});")
        for x in o:
            writer_calls(x, out)
    elif isinstance(o, dict):
        out.append(f"w.map({len(o)});")
        for k, v in o.items():
            writer_calls(k, out)
            writer_calls(v, out)
    else:
        raise TypeError(type(o))


def mp_objects():
    ints = [0, 1, 127, 128, 255, 256, 65535, 65536, 2 ** 32 - 1, 2 ** 32, 2 ** 63 - 1, -1, -32, -33, -128, -129,
            -32768, -32769, -(2 ** 31), -(2 ** 31) - 1, -(2 ** 63)]
    floats = [0.0, -1.5, 1e300, 3.141592653589793, -0.0, 1e-310]
    strs = ["", "a" * 31, "b" * 32, "c" * 255, "d" * 256, "急停还按着", "x" * 70000]
    bins = [b"", b"\x00\x01\x02", bytes(range(256)) * 2, bytes(70000)]
    yield {"ints": ints, "floats": floats}
    for s in strs:
        yield {"s": s}
    for b in bins:
        yield {"b": b}
    yield {"arr15": list(range(15)), "arr16": list(range(16)), "nil": None, "t": True, "f": False}
    yield {f"k{i}": i for i in range(15)}
    yield {f"k{i}": i for i in range(16)}
    yield {"port": 1, "action": "move_joints", "caller": "agent", "call_id": "c-17",
           "args": {"s1": 60.0, "s2": -6.0, "s3": 30.0, "s4": 0.0, "s5": 0.0, "speed": 60.0, "duration_ms": 200.0}}
    yield {"nest": [[[[]]], {"a": {"b": {"c": [1, 2, {"d": None}]}}}]}
    yield {}


def sts_packet(pid, instr, params):
    body = bytes([pid, len(params) + 2, instr]) + bytes(params)
    return b"\xff\xff" + body + bytes([(~sum(body)) & 0xFF])


def main():
    random.seed(20261213)
    lines = ["// 自动生成：tools/gen_vectors.py（用上位机 Python 实现算出标准答案）。不要手改。",
             "#pragma once", "#include <array>", "#include <climits>", "#include <cmath>", "#include <cstdint>",
             '#include "../src/mpack.hpp"', "namespace vec {"]

    # ---------------- MessagePack：写出来的字节一致，解析后再写回也一致
    objs = list(mp_objects())
    for i, o in enumerate(objs):
        calls = []
        writer_calls(o, calls)
        exp = mpack.packb(o)
        lines.append(f"static const uint8_t MP{i}[] = {carr(exp)};")
        lines.append(f"inline void mp_write{i}(mp::Writer& w) {{ {' '.join(calls)} }}")
    lines.append("struct MpVec { const uint8_t* bytes; size_t n; void (*write)(mp::Writer&); };")
    lines.append("static const MpVec MP_VECS[] = {" + ",".join(
        f"{{MP{i}, {len(mpack.packb(o))}, mp_write{i}}}" for i, o in enumerate(objs)) + "};")
    # 解析器必须拒绝的输入
    bad = [b"\xc1", b"\x92\x01", b"\xdc\xff\xff", b"\xda\x00\x05ab", b"\x81\x01", b"\xcb\x00\x00",
           b"\x91" * 40 + b"\xc0", b"\x82\xa1a\x01",
           b"\xa2\xe5\x8f", b"\xd9\x02\xff\xfe", b"\x81\xa3\xed\xa0\x80\x01", b"\xa2\xc0\x80"]   # 半个汉字、非法字节、代理区、过长编码
    for i, b in enumerate(bad):
        try:
            mpack.unpackb(b)
        except mpack.PackError:
            pass
        else:
            raise SystemExit(f"上位机居然能解 {b!r}：对照向量不成立")
        lines.append(f"static const uint8_t MPBAD{i}[] = {carr(b)};")
    lines.append("struct Bytes { const uint8_t* p; size_t n; };")
    lines.append("static const Bytes MP_BAD[] = {" + ",".join(f"{{MPBAD{i}, {len(b)}}}" for i, b in enumerate(bad)) + "};")

    # ---------------- COBS
    cases = [b"", b"\x00", b"\x00\x00", b"\x11\x22\x00\x33", b"\x11\x22\x33\x44", b"\x11\x00\x00\x00",
             bytes(range(1, 254)), bytes(range(1, 255)), bytes(range(1, 256)), bytes(range(0, 256)),
             bytes([1]) * 254 + b"\x00", bytes([7]) * 508, bytes([9]) * 600 + b"\x00\x00" + bytes([3]) * 300]
    for _ in range(20):
        n = random.randint(0, 900)
        cases.append(bytes(random.choice([0, random.randint(1, 255)]) for _ in range(n)))
    for i, c in enumerate(cases):
        lines.append(f"static const uint8_t CIN{i}[] = {carr(c)};")
        lines.append(f"static const uint8_t COUT{i}[] = {carr(cobs.encode(c))};")
    lines.append("struct CobsVec { const uint8_t* in; size_t n; const uint8_t* out; size_t m; };")
    lines.append("static const CobsVec COBS_VECS[] = {" + ",".join(
        f"{{CIN{i}, {len(c)}, COUT{i}, {len(cobs.encode(c))}}}" for i, c in enumerate(cases)) + "};")

    # ---------------- CRC
    crcs = []
    for i in range(12):
        b = bytes(random.randint(0, 255) for _ in range(random.randint(0, 300)))
        lines.append(f"static const uint8_t CRCIN{i}[] = {carr(b)};")
        crcs.append((i, len(b), zlib.crc32(b) & 0xFFFFFFFF, ident.crc16_ccitt_false(b)))
    lines.append("struct CrcVec { const uint8_t* p; size_t n; uint32_t c32; uint16_t c16; };")
    lines.append("static const CrcVec CRC_VECS[] = {" + ",".join(
        f"{{CRCIN{i}, {n}, 0x{c32:08x}u, 0x{c16:04x}}}" for i, n, c32, c16 in crcs) + "};")

    # ---------------- 帧
    frames = [(F.HELLO_ACK, {"version": "2.1", "fw": "h-core-0.1.0", "ports": 6, "safe_stop": []}, 1, 7, 0),
              (F.ACTION_DONE, {"call_id": "c-3", "port": 4, "status": "done", "code": 0,
                               "result": {"holding": True, "opening": 28.0, "force": 8.25}}, 65535, 40000, F.F_FINAL),
              (F.PING, {}, 0, 0, 0),
              (F.EVENT, {"port": -1, "event": "safe_stop", "data": {"cause": "estop"}}, 300, 0, 0),
              (F.IDENTITY, {"port": 1, "raw": bytes(range(96))}, 12, 11, 0)]
    for i, (t, p, seq, ref, fl) in enumerate(frames):
        wire = F.Frame(t, p, seq=seq, ref=ref, flags=fl).to_bytes()
        body = mpack.packb(p)
        lines.append(f"static const uint8_t FRP{i}[] = {carr(body)};")
        lines.append(f"static const uint8_t FRW{i}[] = {carr(wire)};")
    lines.append("struct FrameVec { uint8_t type, flags; uint16_t seq, ref; const uint8_t* payload; size_t plen; "
                 "const uint8_t* wire; size_t wlen; };")
    lines.append("static const FrameVec FRAME_VECS[] = {" + ",".join(
        f"{{{t}, {fl}, {seq}, {ref}, FRP{i}, {len(mpack.packb(p))}, FRW{i}, "
        f"{len(F.Frame(t, p, seq=seq, ref=ref, flags=fl).to_bytes())}}}"
        for i, (t, p, seq, ref, fl) in enumerate(frames)) + "};")

    # ---------------- STS 舵机包（独立的 Python 实现）
    sts = [("ping1", sts_packet(1, 0x01, b"")),
           ("write_goal_3_2048", sts_packet(3, 0x03, bytes([0x2A]) + struct.pack("<H", 2048))),
           ("read_pos_7", sts_packet(7, 0x02, bytes([0x38, 8]))),
           ("sync_goal", sts_packet(0xFE, 0x83, bytes([0x2A, 2, 1]) + struct.pack("<H", 1000) + bytes([2])
                                    + struct.pack("<H", 3000))),
           ("status_6", sts_packet(6, 0x00, struct.pack("<HHH", 2100, 0, 0x8000 | 37)))]
    for name, b in sts:
        lines.append(f"static const uint8_t STS_{name.upper()}[] = {carr(b)};")

    # ---------------- 身份记录 + 标定区（出厂写芯片的格式）
    reg = Registry.load_dir(default_dir())
    keys = sorted(reg.by_key)
    for k in keys:
        m = reg.by_key[k]
        rec = ident.build_record(m, serial=4242)
        cal = ident.build_calib(2.28e-5, -1200, (2048, 2040, 2056, 2048, 2048), 200) if k == "hand-p1" else bytes(32)
        lines.append(f"static const uint8_t ID_{k.replace('-', '_').upper()}[128] = {carr(rec + cal)};")
    lines.append("struct IdVec { const char* key; const uint8_t* img; const char* model; uint16_t vid, pid; uint8_t digest[8]; };")
    lines.append("static const IdVec ID_VECS[] = {" + ",".join(
        f"{{{cstr(k)}, ID_{k.replace('-', '_').upper()}, {cstr(reg.by_key[k].model)}, {reg.by_key[k].vendor_id}, "
        f"{reg.by_key[k].product_id}, {carr(reg.by_key[k].digest)}}}" for k in keys) + "};")

    # ---------------- 参数检查对照：随机用例，上位机 manifest.check_invoke 给标准答案
    cases = []
    for k in keys:
        m = reg.by_key[k]
        for aid, a in m.actions.items():
            specs = a.get("args", [])
            for n in range(60 if specs else 4):
                args = {}
                for s in specs:
                    t = s.get("type")
                    r = random.random()
                    if t in ("number", "integer"):
                        rng = s.get("range") or [-1000, 1000]
                        lim = m.limit_of(f"{aid}.{s['id']}", {})
                        pts = [rng[0], rng[1], (rng[0] + rng[1]) / 2]
                        if lim:
                            lo, hi, _, _ = lim
                            pts += [x for x in (lo, hi) if x is not None]
                            pts += [x + d for x in (lo, hi) if x is not None for d in (-0.5, 0.5, 1e-9)]
                        v = random.choice(pts) if r < 0.5 else random.uniform(rng[0] - 20, rng[1] + 20)
                        if t == "integer" and random.random() < 0.3:
                            v = math.floor(v) + 0.5
                        if random.random() < 0.15:
                            v = int(round(v))
                        if random.random() < 0.03:
                            v = random.choice([True, "12", float("inf"), float("nan"), None])
                    elif t == "boolean":
                        v = random.choice([True, False]) if r < 0.9 else random.choice([1, "true"])
                    else:
                        vals = s.get("values", [])
                        v = random.choice(vals) if r < 0.85 and vals else random.choice(["nope", 3])
                    if random.random() > 0.03:
                        args[s["id"]] = v
                if random.random() < 0.05:
                    args["extra"] = 1
                caller = "agent" if random.random() < 0.75 else "human"
                lowered = {}
                if random.random() < 0.25 and m.limits:
                    lid = random.choice(list(m.limits))
                    lm = m.limits[lid]
                    if lm.get("human_adjustable"):
                        nl = {}
                        if lm.get("max") is not None:
                            nl["max"] = lm["max"] * random.choice([0.5, 0.8, 1.0])
                        if lm.get("min") is not None:
                            nl["min"] = lm["min"] + abs(lm["min"]) * 0.25
                        lowered[lid] = nl
                payload = args if random.random() > 0.02 else [1]
                st, applied, code, _ = m.check_invoke(aid, payload, caller, lowered)
                cases.append((k, aid, payload, caller, lowered, code, applied, specs))
    lines.append("struct InvVec { const char* key; const char* action; const uint8_t* args; size_t alen; uint8_t caller; "
                 "const char* low_id; double low_max, low_min; bool low_has_max, low_has_min; uint8_t code; "
                 "uint8_t napplied; const double* applied; };")
    rows = []
    for i, (k, aid, args, caller, lowered, code, applied, specs) in enumerate(cases):
        enc = mpack.packb(args)
        lines.append(f"static const uint8_t INVA{i}[] = {carr(enc)};")
        vals = []
        if code in (F.OK, F.W_CLAMPED):
            for s in specs:
                v = applied[s["id"]]
                if s.get("type") == "enum":
                    vals.append(float(s["values"].index(v)))
                elif s.get("type") == "boolean":
                    vals.append(1.0 if v else 0.0)
                else:
                    vals.append(float(v))
        lines.append(f"static const double INVV{i}[] = {{{','.join(repr(v) for v in vals) or '0'}}};")
        lid, lmax, lmin, hmax, hmin = "nullptr", 0.0, 0.0, "false", "false"
        if lowered:
            ((lk, lv),) = lowered.items()
            lid = cstr(lk)
            if "max" in lv:
                lmax, hmax = lv["max"], "true"
            if "min" in lv:
                lmin, hmin = lv["min"], "true"
        rows.append(f"{{{cstr(k)}, {cstr(aid)}, INVA{i}, {len(enc)}, {1 if caller == 'agent' else 2}, {lid}, {lmax!r}, "
                    f"{lmin!r}, {hmax}, {hmin}, {code}, {len(vals)}, INVV{i}}}")
    lines.append("static const InvVec INV_VECS[] = {" + ",\n".join(rows) + "};")
    # ---------------- 底盘停车规则：随机的寄存器块和速度，上位机 guard.limit 给标准答案
    rows = []
    for i in range(400):
        b = None
        if i % 10:
            st = random.choice([0x1F, 0x1F, 0x1F, 0x07, 0x17])
            b = guard.Block(st, random.randint(0, 30), i & 0xFF, random.choice([0, 0, 0, 1, 2, 6, 0x0F, 0x11, 0xFF]),
                            random.choice([0, 0, 0, 1, 2, 3, 5]), [random.choice([255, random.randint(0, 60)]) for _ in range(16)],
                            random.choice([255, random.randint(0, 60)]), random.choice([255, random.randint(0, 60)]),
                            random.randint(0, 0xFFFF), random.randint(0, 255))
        a, v = random.uniform(-math.pi, math.pi), random.choice([0.0, random.uniform(5, 240)])
        if b and (b.edge or b.bump) and random.random() < 0.6:      # 多给一些能退开的方向
            a = random.choice([-3, -1, 1, 3]) * math.pi / 4 + random.uniform(-0.2, 0.2)
        vx, vy, wz, human = v * math.cos(a), v * math.sin(a), random.choice([0.0, 0.0, random.uniform(-60, 60)]), i % 3 == 0
        scale, why, side, room = guard.limit(b, vx, vy, wz, human)
        lines.append(f"static const uint8_t GB{i}[] = {carr(b.pack() if b else b'')};")
        rows.append(f"{{{'true' if b else 'false'}, GB{i}, {vx!r}, {vy!r}, {wz!r}, {'true' if human else 'false'}, {scale!r}, {why}, "
                    f"{side}, {float(room)!r}, {cstr(guard.text(why, side, room) if scale <= 0 else '')}}}")
    lines.append("struct GuardVec { bool has; const uint8_t* raw; double vx, vy, wz; bool human; double scale; int why, side; double room; "
                 "const char* text; };")
    lines.append("static const GuardVec GUARD_VECS[] = {" + ",\n".join(rows) + "};")
    lines.append("struct ApproachVec { double left, vmax, acc, v; };")
    lines.append("static const ApproachVec APPROACH_VECS[] = {" + ",".join(
        f"{{{x!r}, {m!r}, {c!r}, {guard.approach(x, m, c)!r}}}" for x in (0.5, 3.0, 16.0, 40.0, 900.0) for m, c in ((170.0, 400.0), (60.0, 118.1)))
        + "};")
    lines.append("}  // namespace vec")
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as fp:
        fp.write("\n".join(lines) + "\n")
    print(f"{OUT}: {len(objs)} 组编码、{len(cases)} 条参数检查、{len(keys)} 个身份记录")


if __name__ == "__main__":
    main()
