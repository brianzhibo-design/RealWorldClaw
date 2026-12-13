import os
import random
import sys
import unittest
import zlib

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from rwc_h1a import ident  # noqa: E402
from rwc_h1a.manifest import Registry, default_dir  # noqa: E402
from rwc_h1a.proto import cobs, frame as F, mpack  # noqa: E402


class TestCOBS(unittest.TestCase):
    def test_known_vectors(self):
        # 维基百科 COBS 条目的例子
        cases = [(b"\x00", b"\x01\x01"), (b"\x00\x00", b"\x01\x01\x01"), (b"\x11\x22\x00\x33", b"\x03\x11\x22\x02\x33"),
                 (b"\x11\x22\x33\x44", b"\x05\x11\x22\x33\x44"), (b"\x11\x00\x00\x00", b"\x02\x11\x01\x01\x01")]
        for raw, enc in cases:
            self.assertEqual(cobs.encode(raw), enc)
            self.assertEqual(cobs.decode(enc), raw)

    def test_roundtrip_random(self):
        rnd = random.Random(7)
        for n in list(range(0, 600, 7)) + [253, 254, 255, 256, 509, 510, 511]:
            raw = bytes(rnd.choice([0, 0, 1, 255, rnd.randrange(256)]) for _ in range(n))
            enc = cobs.encode(raw)
            self.assertNotIn(0, enc)
            self.assertEqual(cobs.decode(enc), raw)

    def test_deframer_resync(self):
        f1 = F.Frame(F.PING, {"a": 1}, seq=1).to_bytes()
        f2 = F.Frame(F.PONG, {"b": 2}, seq=2).to_bytes()
        noise = b"\x13\x37\x99"                    # 丢字节、杂讯：下一个 0x00 之后应当重新对上
        d = cobs.Deframer()
        frames = d.feed(noise + b"\x00" + f1[:5]) + d.feed(f1[5:] + f2)
        parsed = []
        for raw in frames:
            try:
                parsed.append(F.parse(raw))
            except F.FrameError:
                pass
        self.assertEqual([p.type for p in parsed], [F.PING, F.PONG])


class TestMsgPack(unittest.TestCase):
    def test_roundtrip(self):
        obj = {"port": 2, "action": "close_to_force", "args": {"force": 12.0, "speed": 20.0}, "caller": "agent",
               "neg": -5, "big": 70000, "neg_big": -40000, "u64": 2 ** 40, "list": [1, 2.5, "x", None, True, False],
               "bin": b"\x00\x01", "long": "长" * 40, "nested": {"a": [{"b": []}]}}
        self.assertEqual(mpack.unpackb(mpack.packb(obj)), obj)

    def test_known_bytes(self):
        # 与官方 msgpack 一致的编码（fixmap、fixstr、float64）
        self.assertEqual(mpack.packb({"a": 1}), b"\x81\xa1a\x01")
        self.assertEqual(mpack.packb(1.5), b"\xcb\x3f\xf8\x00\x00\x00\x00\x00\x00")
        self.assertEqual(mpack.packb(-1), b"\xff")
        self.assertEqual(mpack.unpackb(b"\xca\x3f\xc0\x00\x00"), 1.5)       # float32 也认

    def test_truncated(self):
        with self.assertRaises(mpack.PackError):
            mpack.unpackb(b"\x82\xa1a")


class TestFrame(unittest.TestCase):
    def test_crc_is_zlib(self):
        self.assertEqual(zlib.crc32(b"123456789"), 0xCBF43926)      # CRC-32 标准校验值

    def test_roundtrip_and_corruption(self):
        fr = F.Frame(F.INVOKE, {"port": 2, "action": "open", "args": {"width": 40.0, "speed": 20.0}}, seq=513, ref=7, flags=F.F_ACK_REQ)
        wire = fr.to_bytes()
        self.assertEqual(wire[-1], 0)
        raw = cobs.decode(wire[:-1])
        back = F.parse(raw)
        self.assertEqual((back.type, back.seq, back.ref, back.flags, back.payload), (fr.type, 513, 7, F.F_ACK_REQ, fr.payload))
        bad = bytearray(raw)
        bad[12] ^= 0x40
        with self.assertRaises(F.FrameError):
            F.parse(bytes(bad))

    def test_too_big_must_fragment(self):
        with self.assertRaises(F.FrameError):
            F.Frame(F.PUT_MANIFEST, {"data": b"x" * 2000}).to_bytes()
        parts = F.fragments(F.PUT_MANIFEST, "data", b"x" * 2000, {"port": 1}, seq=9)
        self.assertEqual([p.payload["frag"] for p in parts], [0, 1, 2])
        self.assertEqual(parts[-1].flags & F.F_MORE, 0)
        for p in parts:
            p.to_bytes()


class TestIdentity(unittest.TestCase):
    def setUp(self):
        self.reg = Registry.load_dir(default_dir())

    def test_crc16_check_value(self):
        self.assertEqual(ident.crc16_ccitt_false(b"123456789"), 0x29B1)

    def test_records_roundtrip(self):
        for key, m in self.reg.by_key.items():
            rec = ident.build_record(m, serial=42)
            d = ident.parse_record(rec)
            self.assertEqual(d["model"], m.model)
            self.assertEqual(d["manifest_digest"], m.digest.hex())
            self.assertEqual(d["port_kind"], m.x_h.get("port_kind"))
            found, code = self.reg.find(d["vendor_id"], d["product_id"], bytes.fromhex(d["manifest_digest"]))
            self.assertIs(found, m)
        arm = ident.parse_record(ident.build_record(self.reg.by_key["arm-h1a"]))
        self.assertEqual(arm["servo_ids"], [1, 2, 3, 4, 5])
        self.assertEqual(arm["v12_max_ma"], 4000)

    def test_bad_crc_rejected(self):
        rec = bytearray(ident.build_record(self.reg.by_key["hand-p1"]))
        rec[0x21] ^= 1
        with self.assertRaises(ident.IdentityError):
            ident.parse_record(bytes(rec))


class TestManifestChecks(unittest.TestCase):
    def setUp(self):
        self.reg = Registry.load_dir(default_dir())

    def test_clamp_reject_permission(self):
        hand = self.reg.by_key["hand-p1"]
        st, ap, code, _ = hand.check_invoke("close_to_force", {"force": 12.0, "speed": 20.0}, "agent")
        self.assertEqual((st, code), ("accepted", F.OK))
        st, ap, code, _ = hand.check_invoke("close_to_force", {"force": 30.0, "speed": 20.0}, "agent")
        self.assertEqual((st, code), ("rejected", F.E_LIMIT))                     # force_max 是 reject
        st, ap, code, _ = hand.check_invoke("close_to_force", {"force": 10.0, "speed": 55.0}, "agent")
        self.assertEqual((st, code, ap["speed"]), ("clamped", F.W_CLAMPED, 40.0))  # speed_max 是 clamp
        st, ap, code, _ = hand.check_invoke("close_to_force", {"force": 60.0, "speed": 20.0}, "agent")
        self.assertEqual(code, F.E_LIMIT)                                          # 超出器件范围
        st, ap, code, _ = hand.check_invoke("set_fingertip_kit", {"kit": "finray"}, "agent")
        self.assertEqual(code, F.E_PERMISSION)                                     # 只许人工
        st, ap, code, _ = hand.check_invoke("close_to_force", {"force": 10.0}, "agent")
        self.assertEqual(code, F.E_PAYLOAD)
        st, ap, code, _ = hand.check_invoke("close_to_force", {"force": 10.0, "speed": 20.0}, "agent", {"force_max": {"max": 8.0}})
        self.assertEqual(code, F.E_LIMIT)                                          # 人工调低后的上限

    def test_tool_generation_excludes_human_only(self):
        from rwc_h1a.manifest import module_tools
        names = [t[0] for t in module_tools(4, self.reg.by_key["hand-p1"])]
        self.assertIn("p4_hand_p1_close_to_force", names)
        self.assertIn("p4_hand_p1_stop", names)
        self.assertNotIn("p4_hand_p1_set_fingertip_kit", names)
        arm_tools = [t[0] for t in module_tools(1, self.reg.by_key["arm-h1a"])]
        self.assertNotIn("p1_h1a_arm_teach_mode", arm_tools)
        schema = dict((t[0], t[2]) for t in module_tools(4, self.reg.by_key["hand-p1"]))["p4_hand_p1_close_to_force"]
        self.assertEqual(schema["properties"]["force"]["maximum"], 20.0)           # 范围与上限的交集


if __name__ == "__main__":
    unittest.main()
