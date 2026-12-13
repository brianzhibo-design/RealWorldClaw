"""把 manifests/*.json 编成核心固件里的离线清单表（src/manifest_tables.hpp）。
清单只有一份来源（JSON）；固件和上位机都从它来，摘要不一致核心会拒绝上电（E_MANIFEST_MISMATCH）。"""
import hashlib
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
MAN = os.path.normpath(os.path.join(HERE, "..", "..", "..", "manifests"))
OUT = os.path.join(HERE, "..", "src", "manifest_tables.hpp")
KIND = {"neck": 1, "shoulder": 2, "waist": 3, "wrist": 4}
TYPES = {"number": 0, "integer": 1, "boolean": 2, "enum": 3}
ON_ARG = {"clamp": 0, "reject": 1}
ON_PROP = {None: 0, "stop": 1, "power_off": 2}


def canonical(m):
    return json.dumps(m, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def callers(lst):
    return (1 if "agent" in lst else 0) | (2 if "human" in lst else 0)


def f(v):
    """双精度字面量：和上位机（Python float）比较边界时逐位一致。"""
    if v is None:
        return "0.0"
    v = float(v)
    if v != v or v in (float("inf"), float("-inf")):
        raise ValueError("清单里不许有无穷大")
    return repr(v)


def cstr(s):
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def main():
    files = sorted(x for x in os.listdir(MAN) if x.endswith(".json") and x != "digests.json")
    out = ["// 自动生成：tools/gen_tables.py。不要手改。", "#pragma once", '#include "tables.hpp"', "namespace rwc {"]
    mods = []
    for fn in files:
        m = json.load(open(os.path.join(MAN, fn), encoding="utf-8"))
        key = fn[:-5].replace("-", "_")
        dg = hashlib.sha256(canonical(m)).digest()[:8]
        lims = m.get("limits", [])
        out.append(f"static const LimitSpec L_{key}[] = {{")
        for lm in lims:
            oe = lm.get("on_exceed", {})
            out.append(f"  {{{cstr(lm['id'])}, {f(lm.get('min'))}, {f(lm.get('max'))}, {str('min' in lm).lower()}, "
                       f"{str('max' in lm).lower()}, {ON_ARG[oe.get('arg', 'reject')]}, {ON_PROP[oe.get('property')]}, "
                       f"{str(bool(lm.get('human_adjustable'))).lower()}, {f(lm.get('monitor_margin', 0.0))}}},")
        out.append("  {nullptr, 0, 0, false, false, 0, 0, false, 0}};")
        acts = m.get("actions", [])
        for a in acts:
            for s in a.get("args", []):
                if s.get("type") == "enum":
                    vals = ", ".join(cstr(v) for v in s["values"])
                    out.append(f"static const char* const E_{key}_{a['id']}_{s['id']}[] = {{{vals}}};")
            out.append(f"static const ArgSpec A_{key}_{a['id']}[] = {{")
            for s in a.get("args", []):
                rng = s.get("range") or [None, None]
                ev = f"E_{key}_{a['id']}_{s['id']}, {len(s['values'])}" if s.get("type") == "enum" else "nullptr, 0"
                out.append(f"  {{{cstr(s['id'])}, {TYPES[s['type']]}, {f(rng[0])}, {f(rng[1])}, {str(s.get('range') is not None).lower()}, "
                           f"{_lim_for(lims, a['id'] + '.' + s['id'])}, {ev}}},")
            out.append("  {nullptr, 0, 0, 0, false, -1, nullptr, 0}};")
        out.append(f"static const ActionSpec ACT_{key}[] = {{")
        for a in acts:
            out.append(f"  {{{cstr(a['id'])}, {int(a.get('index', 0))}, {callers(a.get('callers', []))}, {str(a.get('confirm') == 'physical').lower()}, "
                       f"{str('output_enabled' in a.get('preconditions', [])).lower()}, {str(a.get('interruptible', True)).lower()}, "
                       f"{int(a.get('timeout_ms', 5000))}u, {len(a.get('args', []))}, A_{key}_{a['id']}}},")
        out.append("  {nullptr, 0, 0, false, false, false, 0u, 0, nullptr}};")
        out.append(f"static const PropSpec P_{key}[] = {{")
        for p in m.get("properties", []):
            out.append(f"  {{{cstr(p['id'])}, {callers(p.get('callers', []))}, {_lim_for(lims, p['id']) if p.get('limit') else -1}, "
                       f"{TYPES.get(p.get('type', 'number'), 0)}}},")
        out.append("  {nullptr, 0, -1, 0}};")
        sv = m.get("x_h", {}).get("servos", [])
        out.append(f"static const ServoSpec S_{key}[] = {{")
        for x in sv:
            sr = x.get("sign_right", x.get("sign", 1))
            sl = x.get("sign_left", x.get("sign", 1))
            out.append(f"  {{{x['id']}, {sr}, {sl}, {str(x.get('mode') == 'wheel').lower()}, {f(x.get('phi_deg', 0.0))}, "
                       f"{f(x.get('mm_per_rad', 0.0))}}},")
        out.append("  {0, 0, 0, false, 0.0, 0.0}};")
        SEV = {"info": 0, "warning": 1, "critical": 2}
        REACT = {"none": 0, "stop": 1, "power_off": 2}
        out.append(f"static const EventSpec E_{key}[] = {{")
        for e in m.get("events", []):
            out.append(f"  {{{cstr(e['id'])}, {SEV.get(e.get('severity', 'info'), 0)}, {REACT.get(e.get('core_reaction', 'none'), 0)}}},")
        out.append("  {nullptr, 0, 0}};")
        idn = m["identity"]
        kind = KIND.get(m.get("x_h", {}).get("port_kind", ""), 0)
        smart = str(m["interface"].get("type") == "smart").lower()
        dgs = ", ".join(f"0x{b:02X}" for b in dg)
        mods.append(f"  {{{idn['vendor_id']}, {idn['product_id']}, {{{dgs}}}, {cstr(fn[:-5])}, {cstr(idn['model'])}, {kind}, "
                    f"{smart}, ACT_{key}, P_{key}, L_{key}, S_{key}, {len(sv)}, E_{key}}},")
    out.append("static const ModuleSpec MODULES[] = {")
    out += mods
    out.append("};")
    out.append(f"static constexpr int N_MODULES = {len(mods)};")
    out.append("}  // namespace rwc")
    with open(OUT, "w", encoding="utf-8") as fh:
        fh.write("\n".join(out) + "\n")
    print(f"{OUT}: {len(mods)} 个模块")


def _lim_for(lims, target):
    """和上位机 Manifest.limit_of 一样：按 applies_to 找第一条。"""
    for i, lm in enumerate(lims):
        if target in lm.get("applies_to", []):
            return i
    return -1


if __name__ == "__main__":
    main()
