"""检查画出来的原理图（不看 build.py，只读 .kicad_sch）。最后故意改坏几处，确认每一处都查得出来。"""
import csv
import os
import shutil
import sys
import tempfile

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import design  # noqa: E402
import symbols  # noqa: E402

base = symbols.load(os.path.join(symbols.ELEC, "hand-v1-board", "tools", "verify_sch.py"), "hv1_verify")
base.ROOT_SCH, base.PROJECT_NAME, base.SYM_LIB_NAME = "probe-board.kicad_sch", "probe-board", symbols.LIB
OUT = os.path.normpath(os.path.join(HERE, ".."))
PIN_HEADER = ["ref", "value", "lib_id", "sheet_path", "pin_num", "pin_name", "pin_type", "net", "pin_verified", "footprint"]

# 两脚件：位号 -> 两端的网络。N1 等没有标签的点用 @名字 代表，见 ALIAS
ALIAS = {"@DRV": ("R6", "C8"), "@N2": ("C8", "R7", "R21"), "@N1": ("R7", "R8", "R11", "R22"), "@N0": ("R8", "C9", "R23"), "@G1": ("R9", "C10"),
         "@A1": ("R12", "C11"), "@A2": ("R13", "C12"), "@A3": ("R14", "C13"), "@A4": ("R15", "C14"), "@SWA": ("R29", "U6"), "@SWB": ("R30", "U6"),
         "@BP": ("C3", "U1"), "@DIV": ("R26", "R27", "R31", "C19", "U7"), "@LED": ("R37", "D11")}
TWO = {
    "D1": ("VBUS", "GND"), "C1": ("VBUS", "GND"), "D2": ("VIN", "VBUS"), "C2": ("VIN", "GND"), "C3": ("@BP", "GND"), "C4": ("+3V3", "GND"),
    "R1": ("+3V3", "SDA_PAD"), "R2": ("+3V3", "SCL_PAD"), "R3": ("+3V3", "SDA"), "R4": ("+3V3", "SCL"), "R5": ("SWCLK", "GND"),
    "C5": ("+3V3", "GND"), "C6": ("+3V3", "GND"), "C7": ("NRST", "GND"), "R36": ("+3V3", "NTC_BOARD"), "TH1": ("NTC_BOARD", "GND"),
    "C26": ("NTC_BOARD", "GND"), "R37": ("LED", "@LED"), "D11": ("GND", "@LED"),
    "R6": ("DRIVE", "@DRV"), "C8": ("@DRV", "@N2"), "R7": ("@N2", "@N1"), "R8": ("@N1", "@N0"), "C9": ("@N0", "PROBE_I"), "R11": ("VB", "@N1"),
    "R21": ("@N2", "S_N2"), "R22": ("@N1", "S_N1"), "R23": ("@N0", "S_N0"), "R9": ("PROBE_G", "@G1"), "C10": ("@G1", "GND"), "R10": ("PROBE_G", "GND"),
    "R12": ("PROBE_V1P", "@A1"), "C11": ("@A1", "S_V1P"), "R16": ("S_V1P", "VB"), "R13": ("PROBE_V1N", "@A2"), "C12": ("@A2", "S_V1N"),
    "R17": ("S_V1N", "VB"), "R14": ("PROBE_V2P", "@A3"), "C13": ("@A3", "S_V2P"), "R18": ("S_V2P", "VB"), "R15": ("PROBE_V2N", "@A4"),
    "C14": ("@A4", "S_V2N"), "R19": ("S_V2N", "VB"), "R20": ("S_V1N", "TST"),
    "D4": ("PROBE_I", "GND"), "D5": ("PROBE_V1P", "GND"), "D6": ("PROBE_V1N", "GND"), "D7": ("PROBE_V2P", "GND"), "D8": ("PROBE_V2N", "GND"),
    "D9": ("PROBE_G", "GND"), "D10": ("PROBE_DQ", "GND"), "R34": ("DQ_PU", "PROBE_DQ"), "R35": ("PROBE_DQ", "DQ"),
    "C15": ("MA", "GND"), "C16": ("MB", "GND"), "C17": ("MA", "MB"), "R28": ("RGA", "RGB"), "R29": ("RGA", "@SWA"), "R30": ("@SWB", "RGB"),
    "R32": ("INA_OUT", "ADC_SIG"), "C20": ("ADC_SIG", "GND"), "R26": ("3V3A", "@DIV"), "R27": ("@DIV", "GND"), "R31": ("DITHER", "@DIV"),
    "C19": ("@DIV", "GND"), "R24": ("3V3A", "VB"), "R25": ("VB", "GND"), "C18": ("VB", "GND"), "R33": ("+3V3", "3V3A"), "C21": ("3V3A", "GND"),
    "C22": ("3V3A", "GND"), "C23": ("3V3A", "GND"), "C24": ("3V3A", "GND"), "C25": ("3V3A", "GND"),
}
CHIPS = {
    "J1": {"1": "VBUS", "2": "GND", "3": "SDA_PAD", "4": "SCL_PAD", "5": "GND", "6": "NC", "7": "NC", "8": "ID_PAD"},
    "J2": {"1": "PROBE_I", "2": "PROBE_V1P", "3": "PROBE_V1N", "4": "PROBE_V2P", "5": "PROBE_V2N", "6": "PROBE_G", "7": "GND", "8": "PROBE_DQ", "MP": "GND"},
    "J3": {"1": "+3V3", "2": "SWDIO", "3": "NRST", "4": "SWCLK", "5": "GND", "6": "NC"},
    "D3": {"1": "SDA_PAD", "2": "SCL_PAD", "3": "GND", "4": "ID_PAD", "5": "NC", "6": "NC", "7": "NC", "8": "GND", "9": "NC", "10": "NC"},
    "Q1": {"1": "+3V3", "2": "SDA", "3": "SDA_PAD"}, "Q2": {"1": "+3V3", "2": "SCL", "3": "SCL_PAD"},
    "U1": {"1": "VIN", "2": "GND", "3": "VIN", "4": "@BP", "5": "+3V3"},
    "U2": {"1": "GND", "2": "ID_PAD", "3": "NC", "4": "NC", "5": "NC", "6": "NC"},
    "U3": {"1": "SDA", "20": "SCL", "2": "NC", "3": "NC", "4": "+3V3", "5": "GND", "6": "NRST", "7": "ADC_SIG", "8": "NTC_BOARD", "9": "DQ", "10": "DQ_PU",
           "11": "LED", "12": "TST", "13": "DRIVE", "14": "DITHER", "15": "GAIN", "16": "MUX_A0", "17": "MUX_A1", "18": "SWDIO", "19": "SWCLK"},
    "U4": {"1": "MUX_A0", "2": "3V3A", "3": "GND", "4": "S_N2", "5": "S_N1", "6": "S_V1P", "7": "S_V2P", "8": "MA", "9": "MB", "10": "S_V2N",
           "11": "S_V1N", "12": "S_N0", "13": "S_N1", "14": "3V3A", "15": "GND", "16": "MUX_A1"},
    "U5": {"1": "MB", "2": "RGA", "3": "RGB", "4": "MA", "5": "GND", "6": "REF", "7": "INA_OUT", "8": "3V3A"},
    "U6": {"1": "@SWA", "2": "@SWB", "3": "GND", "4": "GAIN", "5": "3V3A"},
    "U7": {"1": "REF", "2": "GND", "3": "@DIV", "4": "REF", "5": "3V3A"},
}
PROBE = ("PROBE_I", "PROBE_G", "PROBE_V1P", "PROBE_V1N", "PROBE_V2P", "PROBE_V2N")


def number(text):
    """'1.65k 1%' -> 1650.0；'470n X7R' -> 4.7e-7。"""
    head = text.split()[0].split("/")[0]
    mult = {"p": 1e-12, "n": 1e-9, "u": 1e-6, "k": 1e3, "M": 1e6}.get(head[-1])
    return float(head[:-1]) * mult if mult else float(head)


def structure(data):
    bad = []
    dsu, ncs = data["dsu"], set(data["ncs"])
    if len(set(data["uuids"])) != len(data["uuids"]) or data["dups"]:
        bad.append("重复的编号")
    for rp, pm in data["pin_meta"].items():
        deg = len(data["root_pins"][dsu.find(("pt", pm["pt"]))])
        if (pm["pt"] in ncs) == (deg > 1):
            bad.append("引脚悬空或不该接：%s.%s" % rp)
    for name, pt in data["labels"]:
        if len(data["root_pins"].get(dsu.find(("pt", pt)), ())) < 2:
            bad.append("标签没接上：" + name)
    names = {}
    for name, pt in data["labels"]:
        names.setdefault(dsu.find(("pt", pt)), set()).add(name)
    bad += ["两个名字短在一起：%s" % sorted(v) for v in names.values() if len(v) > 1]
    for rail in ("VBUS", "VIN", "3V3A", "GND"):
        if rail not in data["flag_nets"]:
            bad.append("缺电源标志：" + rail)
    return bad


def rules(data):
    """电路规则。"""
    bad, net, comp = [], data["pin_net"], data["components"]
    alias = {}
    for name, refs in ALIAS.items():
        common = None
        for ref in refs:
            mine = {n for (r, _), n in net.items() if r == ref} - {"GND"}
            common = mine if common is None else common & mine
        alias[name] = next(iter(common)) if common and len(common) == 1 else name
    want = {(ref, p): n for ref, pins in CHIPS.items() for p, n in pins.items()}
    for ref, pins in CHIPS.items():
        for p, n in pins.items():
            if net.get((ref, p)) != alias.get(n, n):
                bad.append("%s 第 %s 脚应接 %s，实际 %s" % (ref, p, n, net.get((ref, p))))
    for ref, pair in TWO.items():
        got = (net.get((ref, "1")), net.get((ref, "2")))
        need = tuple(alias.get(n, n) for n in pair)
        polar = ref[0] == "D" and ref not in ("D4", "D5", "D6", "D7", "D8", "D9", "D10")
        if got != need and (polar or got != need[::-1]):
            bad.append("%s 应接 %s，实际 %s" % (ref, pair, got))
    known = set(CHIPS) | set(TWO)
    bad += ["没有登记的元件：" + r for r, c in comp.items() if not c["is_power"] and r not in known and not r.startswith("TP")]
    values = {ref: v[1] for ref, v in design.PARTS.items()}
    values.update({r: design.R_LINE for r in ("R12", "R13", "R14", "R15", "R21", "R22", "R23")})
    values.update({r: design.R_BIAS for r in ("R10", "R11", "R16", "R17", "R18", "R19", "R20")})
    values.update({r: design.C_LINE for r in ("C11", "C12", "C13", "C14")})
    values.update({"C15": design.C_CM, "C16": design.C_CM, "C17": design.C_DIFF, "R24": design.R_VB[0], "R25": design.R_VB[1], "R26": design.R_REF,
                   "R27": design.R_REF, "R31": design.R_DITHER, "R32": design.R_ADC, "C20": design.C_ADC, "R34": design.R_DQ})
    for ref, v in values.items():
        if ref in comp and abs(number(comp[ref]["value"]) / v - 1) > 1e-6:
            bad.append("%s 的值和仿真用的不一样：%s" % (ref, comp[ref]["value"]))
    # 直流隔离：从每根电极线出发，只穿过电阻，看能走到哪里。到得了的只许是地，且那条路至少 1 MΩ 或经电容
    adj = {}
    for ref, pair in TWO.items():
        if ref[0] == "R" and (ref, "1") in net:
            a, b = net[(ref, "1")], net[(ref, "2")]
            adj.setdefault(a, []).append((b, ref))
            adj.setdefault(b, []).append((a, ref))
    for start in PROBE:
        seen, todo = {start}, [start]
        while todo:
            for nxt, _ in adj.get(todo.pop(), []):
                if nxt not in seen:
                    seen.add(nxt)
                    if nxt != "GND":
                        todo.append(nxt)
        live = seen & {"+3V3", "3V3A", "VB", "VIN", "VBUS", "DRIVE", "TST", "DQ", "DQ_PU", "REF"}
        if live:
            bad.append("%s 有直流通路到 %s" % (start, sorted(live)))
    before = sum(number(c["value"]) for r, c in comp.items() if r[0] == "C" and "VBUS" in (net.get((r, "1")), net.get((r, "2"))))
    after = sum(number(c["value"]) for r, c in comp.items() if r[0] == "C" and {net.get((r, "1")), net.get((r, "2"))} & {"VIN", "+3V3", "3V3A"})
    if before > 1e-6 or after > 47e-6:
        bad.append("电容超过接口规范：二极管前 %.2f µF，后 %.1f µF" % (before * 1e6, after * 1e6))
    assert len(want) > 90
    return bad


def read_csv(path):
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.reader(f))


def exports(data):
    pins, nets, _ = base.build_export_tables(data)
    folder = os.path.join(OUT, "exports")
    return ["导出表和图不一致：" + name for name, rows in (("pinout.csv", pins), ("netlist.csv", nets)) if read_csv(os.path.join(folder, name))[1:] != rows]


def swap_label(text, old, new, nth=0):
    """把第 nth 个名叫 old 的标签改名。"""
    parts = text.split('(label "%s"' % old)
    assert len(parts) > nth + 1, old
    return ('(label "%s"' % old).join(parts[:nth + 1]) + '(label "%s"' % new + ('(label "%s"' % old).join(parts[nth + 1:])


def once(text, old, new):
    assert old in text, old
    return text.replace(old, new, 1)


MUTANTS = (
    ("探头的 I 和 G 接反", lambda t: swap_label(swap_label(swap_label(t, "PROBE_I", "TMPX"), "PROBE_G", "PROBE_I"), "TMPX", "PROBE_G")),
    ("测温线和 G 环短在一起", lambda t: swap_label(t, "PROBE_DQ", "PROBE_G")),
    ("V1+ 的偏置改接到激励", lambda t: swap_label(t, "VB", "DRIVE", 1)),
    ("多路开关两路对调", lambda t: swap_label(swap_label(swap_label(t, "S_V1P", "TMPX", 1), "S_V2P", "S_V1P", 1), "TMPX", "S_V2P")),
    ("参考电阻的值画错", lambda t: once(t, '"150 0.1% 25ppm"', '"1.5k 0.1% 25ppm"')),
    ("二极管前的电容太大", lambda t: once(t, '"470n/25V"', '"4.7u/25V"')),
    ("少打一个不连接标记", lambda t: once(t, "(no_connect", "(no_connect_removed")),
    ("模拟电源漏了一处", lambda t: swap_label(t, "3V3A", "3V3B", 1)),
    ("SDA 两侧短在一起，绕过隔离管", lambda t: swap_label(t, "SDA_PAD", "SDA", 1)),
)


def main():
    data = base.flatten_project(OUT)
    bad = structure(data) + rules(data) + exports(data)
    for line in bad:
        print("  错误：" + line)
    missed = 0
    if not bad:
        raw = data["raw"]
        for name, change in MUTANTS:
            tmp = tempfile.mkdtemp()
            try:
                with open(os.path.join(tmp, base.ROOT_SCH), "w", encoding="utf-8", newline="\n") as f:
                    f.write(change(raw))
                mutant = base.flatten_project(tmp)
                found = structure(mutant) + rules(mutant)
            finally:
                shutil.rmtree(tmp)
            missed += not found
            print("  改坏“%s”：%s" % (name, "查出 %d 处，例如 %s" % (len(found), found[0]) if found else "没查出来"))
    n = sum(not c["is_power"] for c in data["components"].values())
    print("result: %s (%d errors) components=%d nets=%d" % ("FAIL" if bad or missed else "PASS", len(bad) + missed, n, len(data["net_pins"])))
    return 1 if bad or missed else 0


if __name__ == "__main__":
    sys.exit(main())
