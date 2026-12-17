"""用上位机真正发出去的字节（rwc_h1a.face 的 SimFace + json.dumps(ensure_ascii=False)）生成面部屏协议对照向量。
输出 test/face_vectors.hpp：每条 = 一行字节 + 屏应当执行的动作（规范写法）+ 回复开头。"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", ".."))
from rwc_h1a.face import EXPRESSIONS, SimFace  # noqa: E402

cases = []        # (bytes, expect, reply_prefix)


class _CaptureFace(SimFace):
    """捕获真正发往屏端的未脱敏载荷（SimFace.history 会脱敏 code/qr）。"""

    def __init__(self, face_type="F0"):
        super().__init__(face_type)
        self.wire = []

    def send(self, msg):
        self.wire.append(dict(msg))
        return super().send(msg)


def sent(fn, face="F1"):
    f = _CaptureFace(face)
    fn(f)
    return [(json.dumps(m, ensure_ascii=False) + "\n").encode("utf-8") for m in f.wire], f.wire


def add_calls(fn, expects, face="F1"):
    lines, msgs = sent(fn, face)
    assert len(lines) == len(expects), (msgs, expects)
    for b, e in zip(lines, expects):
        cases.append((b, e, '{"ok":true}'))


HELLO_F0 = '{"hello":"rwc-face","w":320,"h":240,"caps":["text"],"safe":[8,64,304,112],"fw":"0.2.0"}'
cases.append((b'{"cmd":"hello"}\n', "", HELLO_F0))                                # 还没设面型号：按 F0
add_calls(lambda f: f.set_face("F1"), ["save_face|F1"])                       # 上位机按配置设成全屏面
cases.append((b'{"cmd":"hello"}\n', "",
              '{"hello":"rwc-face","face":"F1","w":320,"h":240,"caps":["qr","text"],"safe":[8,18,304,176],"fw":"0.2.0"}'))
for i, e in enumerate(EXPRESSIONS):
    add_calls(lambda f, e=e: f.expression(e), [f"expr|{i}"])
for t, s in (("请按背部确认键", 10), ("配对码 482913  指纹 9F:3A:77:C2:10:5B", 120), ("配对成功：test-agent", 5),
             ("引号\"和反斜杠\\和换行\n和制表\t", 8), ("表情😀和生僻字龘", 8), ("x" * 80, 8), ("长" * 70, 8), ("", 8)):
    add_calls(lambda f, t=t, s=s: f.text(t, s), [f"text|{t[:64]}|{s}"])
FP = "9f3a77c2105baa01" + "0" * 48
QR = f"rwc://pair?host=rwc-h1a-1a2b.local&port=8443&code=482913&fp={FP}"
add_calls(lambda f: f.show_pairing("482913", "9F:3A:77:C2:10:5B:AA:01", 120, qr=QR),           # 真正的配对画面
          ["code|482913|120", f"qr|{QR}|120", "text|指纹 9F:3A:77:C2:10:5B:AA:01|120"])
add_calls(lambda f: f.end_pairing(), ["clear"])
add_calls(lambda f: f.clear(), ["clear"])
add_calls(lambda f: f.set_face("F0"), ["save_face|F0"], face="F0")             # 换回标准面罩：上位机不发二维码
add_calls(lambda f: f.show_pairing("482913", "9F:3A:77:C2:10:5B:AA:01", 120, qr=QR),
          ["code|482913|120", "text|指纹 9F:3A:77:C2:10:5B:AA:01|120"], face="F0")
cases.append((f'{{"cmd":"qr","data":"{QR}","s":120}}\n'.encode(), "", '{"err":"no qr on this face'))   # 硬发也不显示
cases.append((b'{"cmd":"hello"}\n', "",
              '{"hello":"rwc-face","face":"F0","w":320,"h":240,"caps":["text"],"safe":[8,64,304,112],"fw":"0.2.0"}'))
add_calls(lambda f: f.set_face("F3"), ["save_face|F3"], face="F3")

raw = [
    (b'{"cmd":"hello"}\n', "", '{"hello":"rwc-face","face":"F3","w":320,"h":240,"caps":["qr","text"],"safe":[6,6,308,228]'),
    (b'{"cmd":"bright","v":0.6}\n', "bright|0.60", '{"ok":true}'),
    (b'{"cmd":"bright","v":0}\n', "bright|0.05", '{"ok":true}'),
    (b'{"cmd":"bright","v":7}\n', "bright|1.00", '{"ok":true}'),
    (b'{"cmd":"text","text":"\\u4f60\\u597d\\ud83d\\ude00","s":3}\n', "text|你好😀|3", '{"ok":true}'),
    (b'{"cmd":"text","text":"x","s":0}\n', "text|x|1", '{"ok":true}'),
    (b'{"cmd":"text","text":"x","s":99999}\n', "text|x|600", '{"ok":true}'),
    (b'{"cmd":"text","text":"x"}\n', "text|x|5", '{"ok":true}'),
    (b'  { "s" : 7 , "text" : "y" , "cmd" : "text" , "extra" : {"a":[1,2,{"b":null}]} }  \n', "text|y|7", '{"ok":true}'),
    (b'{"cmd":"set_face","face":"F2"}\n', "save_face|F2", '{"ok":true}'),
    (b'{"cmd":"hello"}\n', "", '{"hello":"rwc-face","face":"F2"'),
    (b'{"cmd":"set_face","face":"F9"}\n', "", '{"err":'),
    (b'{"cmd":"expr","name":"angry"}\n', "", '{"err":'),
    (b'{"cmd":"code","code":"12a456"}\n', "", '{"err":'),
    (b'{"cmd":"code","code":"123"}\n', "", '{"err":'),
    (b'{"cmd":"qr","data":""}\n', "", '{"err":'),
    (b'{"cmd":"warp"}\n', "", '{"err":'),
    (b'{"cmd":"text","text":"bad\\x"}\n', "", '{"err":'),
    (b'{"cmd":"text","text":"\\udc00"}\n', "", '{"err":'),
    (b'{"cmd":"text","text":"a"} trailing\n', "", '{"err":'),
    (b'{"cmd":"text","text":"\xe5\x8f"}\n', "", '{"err":"not utf-8"'),
    (b'[1,2]\n', "", '{"err":'),
    (b'{"text":"no cmd"}\n', "", '{"err":"no cmd"'),
    (b'{"cmd":"expr","name":"happy"}\r\n', "expr|1", '{"ok":true}'),
    (b'{"cmd":"text","text":"' + b"z" * 1100 + b'"}\n', "", '{"err":"line too long"'),
    (b'{"cmd":"expr","name":"sad"}\n', "expr|4", '{"ok":true}'),       # 超长行之后能重新同步
]
cases += raw


def c_bytes(b):
    return '"' + "".join(f"\\x{x:02x}" for x in b) + '"'


def c_str(s):
    return c_bytes(s.encode("utf-8"))


out = ["// 由 tools/gen_face_vectors.py 生成，别手改。", "#pragma once", "#include <cstddef>",
       "struct FaceVec { const char* line; size_t n; const char* expect; const char* reply; };",
       "static const FaceVec FACE_VECS[] = {"]
for b, e, r in cases:
    out.append(f"  {{{c_bytes(b)}, {len(b)}, {c_str(e)}, {c_str(r)}}},")
out.append("};")
p = os.path.join(HERE, "..", "test", "face_vectors.hpp")
with open(p, "w", encoding="utf-8") as f:
    f.write("\n".join(out) + "\n")
print(f"{p}: {len(cases)} 条")
