"""RWC-H1A 离线自检与点亮前诊断（rwc doctor，纯 Python 标准库，不联网、不碰硬件）。"""
from __future__ import annotations

import ast
import csv
import json
import os
import re
import sys
import types

from . import manifest as manifest_mod
from . import safety
from .sim.core_sim import SimCore

EXPECTED_MANIFESTS = ("head-h1a", "arm-h1a", "base-h1a", "hand-p1", "hand-v1", "tool-t1", "tool-g1")
_PIN_HEX_RE = re.compile(r"^[0-9a-fA-F]{64}$")
_PIN_COLON_RE = re.compile(r"^(?:[0-9a-fA-F]{2}:){31}[0-9a-fA-F]{2}$")
_HPP_MOD_RE = re.compile(r'\{\s*\d+\s*,\s*\d+\s*,\s*\{((?:\s*0x[0-9a-fA-F]{2}\s*,?){8})\}\s*,\s*"([a-z0-9-]+)"')
_PY_BASE_R_RE = re.compile(r"^\s*BASE_R\s*=\s*([0-9]+(?:\.[0-9]+)?)", re.MULTILINE)
_CPP_BASE_R_RE = re.compile(r"\bBASE_R\s*=\s*([0-9]+(?:\.[0-9]+)?)f?\b")


def _result(name: str, status: str, message: str, detail=None) -> dict:
    item = {"name": name, "status": status, "message": message}
    if detail is not None:
        item["detail"] = detail
    return item


def _has_pkg_files(path: str) -> bool:
    return any(os.path.isdir(os.path.join(path, d)) for d in ("manifests", "firmware", "rwc_h1a"))


def _locate_roots(repo_root: str | None = None, cwd: str | None = None) -> tuple[str | None, str | None]:
    """定位 (repo_dir, pkg_dir)。显式传 repo_root 时只检查该目录，不回退到 cwd 或包安装路径。"""
    if repo_root is not None:
        p = os.path.abspath(repo_root)
        if not os.path.isdir(p):
            return None, None
        sub = os.path.join(p, "software", "humanoid-a")
        if os.path.isdir(sub) and _has_pkg_files(sub):
            return p, sub
        if _has_pkg_files(p):
            parent_repo = os.path.normpath(os.path.join(p, "..", ".."))
            if os.path.isdir(os.path.join(parent_repo, "hardware")) and os.path.isdir(
                os.path.join(parent_repo, "software", "humanoid-a")
            ):
                return parent_repo, p
            return p if os.path.isdir(os.path.join(p, "hardware")) else None, p
        return (p if os.path.isdir(os.path.join(p, "hardware")) else None), None

    cur = os.path.abspath(cwd or os.getcwd())
    while True:
        sub = os.path.join(cur, "software", "humanoid-a")
        if os.path.isfile(os.path.join(sub, "manifests", "digests.json")):
            return cur, sub
        if os.path.isfile(os.path.join(cur, "manifests", "digests.json")) and os.path.isdir(os.path.join(cur, "rwc_h1a")):
            parent_repo = os.path.normpath(os.path.join(cur, "..", ".."))
            if os.path.isdir(os.path.join(parent_repo, "hardware")):
                return parent_repo, cur
            return None, cur
        nxt = os.path.dirname(cur)
        if nxt == cur:
            return None, None
        cur = nxt


def check_python_version(version_info=None) -> dict:
    v = tuple((version_info if version_info is not None else sys.version_info)[:3])
    ver = f"{v[0]}.{v[1]}.{v[2]}"
    if v >= (3, 11):
        return _result("python_version", "PASS", f"Python {ver}（客户端与服务端均支持）")
    if v >= (3, 9):
        return _result("python_version", "WARN", f"Python {ver}（仅支持客户端/CLI/MCP；守护进程 rwc-robotd 需 3.11+）")
    return _result("python_version", "FAIL", f"Python {ver} 低于最低要求 3.9")


def check_stdlib_only(src_dir: str | None = None) -> dict:
    stdlib = getattr(sys, "stdlib_module_names", None)
    if stdlib is None:
        return _result("stdlib_only", "SKIP", "Python < 3.10 无 sys.stdlib_module_names，跳过离线 AST 核对")
    root_dir = os.path.abspath(src_dir or os.path.dirname(os.path.abspath(__file__)))
    n_files = 0
    bad = []
    for base, dirs, files in os.walk(root_dir):
        dirs[:] = sorted(d for d in dirs if d != "__pycache__")
        for fn in sorted(files):
            if not fn.endswith(".py"):
                continue
            n_files += 1
            path = os.path.join(base, fn)
            rel = os.path.relpath(path, root_dir)
            try:
                with open(path, encoding="utf-8") as f:
                    tree = ast.parse(f.read(), filename=rel)
            except (OSError, SyntaxError) as e:
                bad.append(f"{rel}: {e}")
                continue
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        top = alias.name.split(".")[0]
                        if top not in stdlib and top != "rwc_h1a":
                            bad.append(f"{rel}: {top}")
                elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                    top = node.module.split(".")[0]
                    if top not in stdlib and top != "rwc_h1a":
                        bad.append(f"{rel}: {top}")
    if bad:
        return _result("stdlib_only", "FAIL", f"发现 {len(bad)} 处非标准库导入或语法错误", sorted(set(bad)))
    return _result("stdlib_only", "PASS", f"已扫描 {n_files} 个文件，0 个第三方依赖")


def _parse_hpp_digests(hpp_path: str) -> dict[str, str]:
    with open(hpp_path, encoding="utf-8") as f:
        txt = f.read()
    out = {}
    for m in _HPP_MOD_RE.finditer(txt):
        hex_bytes = re.findall(r"0x([0-9a-fA-F]{2})", m.group(1))
        out[m.group(2)] = "".join(hex_bytes).lower()
    return out


def check_manifest_digests(pkg_dir: str | None) -> dict:
    if pkg_dir is None:
        return _result("manifest_digests", "SKIP", "未在仓库检出目录内，跳过清单摘要核对")
    mdir = os.path.join(pkg_dir, "manifests")
    dpath = os.path.join(mdir, "digests.json")
    if not os.path.isfile(dpath):
        return _result("manifest_digests", "SKIP", "未找到 manifests/digests.json，跳过清单摘要核对")
    try:
        with open(dpath, encoding="utf-8") as f:
            digests = json.load(f)
    except (OSError, ValueError) as e:
        return _result("manifest_digests", "FAIL", f"无法读取 digests.json：{e}")
    if not isinstance(digests, dict):
        return _result("manifest_digests", "FAIL", "digests.json 根对象格式错误")

    errors = []
    extra = sorted(set(digests) - set(EXPECTED_MANIFESTS))
    if extra:
        errors.append(f"digests.json 含未预期项：{', '.join(extra)}")

    hpp_path = os.path.join(pkg_dir, "firmware", "h-core", "src", "manifest_tables.hpp")
    hpp_digests = None
    if os.path.isfile(hpp_path):
        try:
            hpp_digests = _parse_hpp_digests(hpp_path)
        except OSError as e:
            errors.append(f"无法读取 manifest_tables.hpp：{e}")
    else:
        errors.append("缺少 firmware/h-core/src/manifest_tables.hpp")

    for key in EXPECTED_MANIFESTS:
        jpath = os.path.join(mdir, f"{key}.json")
        if not os.path.isfile(jpath):
            errors.append(f"缺少 manifests/{key}.json")
            continue
        try:
            with open(jpath, encoding="utf-8") as f:
                data = json.load(f)
            actual = manifest_mod.digest(data).hex()
        except (OSError, ValueError) as e:
            errors.append(f"{key}.json 解析失败：{e}")
            continue
        rec = digests.get(key)
        expected = rec.get("manifest_digest", "").lower() if isinstance(rec, dict) else ""
        if not expected:
            errors.append(f"digests.json 缺少 {key}")
        elif actual != expected:
            errors.append(f"{key}: JSON 摘要 {actual} != digests.json {expected}")
        if hpp_digests is not None:
            hpp_val = hpp_digests.get(key)
            if not hpp_val:
                errors.append(f"manifest_tables.hpp 缺少 {key}")
            elif actual != hpp_val:
                errors.append(f"{key}: JSON 摘要 {actual} != manifest_tables.hpp {hpp_val}")

    if errors:
        return _result("manifest_digests", "FAIL", f"清单摘要不一致（{len(errors)} 项）：{errors[0]}", errors)
    return _result("manifest_digests", "PASS", f"{len(EXPECTED_MANIFESTS)}/{len(EXPECTED_MANIFESTS)} 模块清单摘要与 digests.json 及 manifest_tables.hpp 一致")


def check_base_radius_parity(pkg_dir: str | None) -> dict:
    if pkg_dir is None:
        return _result("base_radius_parity", "SKIP", "未在仓库检出目录内，跳过底盘半径核对")
    kin_path = os.path.join(pkg_dir, "rwc_h1a", "kin.py")
    base_path = os.path.join(pkg_dir, "manifests", "base-h1a.json")
    core_path = os.path.join(pkg_dir, "firmware", "h-core", "src", "core.cpp")
    if not any(os.path.isfile(p) for p in (kin_path, base_path, core_path)):
        return _result("base_radius_parity", "SKIP", "未找到底盘半径源文件，跳过一致性核对")

    vals: dict[str, float] = {}
    errors = []
    if os.path.isfile(kin_path):
        with open(kin_path, encoding="utf-8") as f:
            m = _PY_BASE_R_RE.search(f.read())
        if m:
            vals["kin"] = float(m.group(1))
        else:
            errors.append("kin.py 未找到 BASE_R")
    else:
        errors.append("缺少 rwc_h1a/kin.py")

    if os.path.isfile(base_path):
        try:
            with open(base_path, encoding="utf-8") as f:
                bd = json.load(f)
            vals["manifest"] = float(bd["x_h"]["kinematics"]["wheel_ring_radius_mm"])
        except (OSError, ValueError, KeyError, TypeError) as e:
            errors.append(f"base-h1a.json 缺少 wheel_ring_radius_mm：{e}")
    else:
        errors.append("缺少 manifests/base-h1a.json")

    if os.path.isfile(core_path):
        with open(core_path, encoding="utf-8") as f:
            m = _CPP_BASE_R_RE.search(f.read())
        if m:
            vals["core.cpp"] = float(m.group(1))
        else:
            errors.append("core.cpp 未找到 BASE_R")
    else:
        errors.append("缺少 firmware/h-core/src/core.cpp")

    if errors:
        return _result("base_radius_parity", "FAIL", errors[0], errors)
    ref = vals["kin"]
    if any(abs(v - ref) > 1e-6 for v in vals.values()):
        msg = f"BASE_R 不一致：kin={vals['kin']}, manifest={vals['manifest']}, core.cpp={vals['core.cpp']} mm"
        return _result("base_radius_parity", "FAIL", msg, vals)
    return _result("base_radius_parity", "PASS", f"BASE_R 一致：kin={vals['kin']}, manifest={vals['manifest']}, core.cpp={vals['core.cpp']} mm")


def check_sim_safety_smoke(pkg_dir: str | None) -> dict:
    finray = safety.AGENT.get("finray_force_max")
    tilt = safety.AGENT.get("tilt_no_drive")
    errors = []
    if finray != 8.0:
        errors.append(f"finray_force_max={finray}（期望 8.0 N）")
    if tilt != 8.0:
        errors.append(f"tilt_no_drive={tilt}（期望 8.0°）")

    mdir = None
    if pkg_dir and os.path.isfile(os.path.join(pkg_dir, "manifests", "digests.json")):
        mdir = os.path.join(pkg_dir, "manifests")
    else:
        try:
            mdir = manifest_mod.default_dir()
        except FileNotFoundError:
            mdir = None

    if mdir is None:
        if errors:
            return _result("sim_safety_smoke", "FAIL", "；".join(errors), errors)
        return _result("sim_safety_smoke", "WARN", f"finray={finray} N、tilt_no_drive={tilt}°（未找到 manifests，跳过 SimCore 冒烟）")

    try:
        reg = manifest_mod.Registry.load_dir(mdir)
        g1 = reg.by_key.get("tool-g1")
        if g1 is None or g1.product_id != 0x1104:
            errors.append("未识别 tool-g1 (0x1104)")
        else:
            sim = SimCore(reg)
            sim.attach(5, "tool-g1")
            p5 = sim.ports[5]
            if p5.state != "ready" or p5.manifest is None or p5.manifest.product_id != 0x1104:
                errors.append(f"SimCore 挂载 tool-g1 失败：state={p5.state}")
            sim._stop_all(types.SimpleNamespace(seq=1))
            sim.set_estop(True)
            if not sim.estop or "estop" not in sim.safe_stop or sim.runs:
                errors.append("stop_all / 急停安全态异常")
    except Exception as e:  # noqa: BLE001
        errors.append(f"SimCore 冒烟异常：{e}")

    if errors:
        return _result("sim_safety_smoke", "FAIL", errors[0], errors)
    return _result("sim_safety_smoke", "PASS", f"finray={finray} N，tilt_no_drive={tilt}°，tool-g1 (0x1104) 就绪，stop_all/急停安全态正常")


def check_tls_pin_policy(tls_pin: str | None = None, insecure_no_pin: bool = False) -> dict:
    if tls_pin is not None:
        if not isinstance(tls_pin, str) or any(ord(ch) <= 0x20 or ord(ch) == 0x7F for ch in tls_pin):
            return _result("tls_pin_policy", "FAIL", "TLS 指纹格式无效：包含空白或控制字符")
        body = tls_pin[7:] if tls_pin.lower().startswith("sha256:") else tls_pin
        if not (_PIN_HEX_RE.fullmatch(body) or _PIN_COLON_RE.fullmatch(body)):
            return _result("tls_pin_policy", "FAIL", "TLS 指纹格式无效：须为 64 位十六进制 SHA-256（可选 sha256: 前缀或冒号分隔）")
        if insecure_no_pin:
            return _result("tls_pin_policy", "WARN", "已提供合法 --tls-pin，但同时传入了 --insecure-no-pin（禁止跳过指纹固定）")
        return _result("tls_pin_policy", "PASS", "TLS SHA-256 指纹格式有效（64 位十六进制）")
    if insecure_no_pin:
        return _result("tls_pin_policy", "WARN", "已启用 --insecure-no-pin：跳过 TLS 证书指纹固定，仅限受控开发/首次配对")
    return _result("tls_pin_policy", "SKIP", "未传入 --tls-pin（如需校验请提供 SHA-256 指纹）")


def check_electronics_pinout_index(repo_dir: str | None) -> dict:
    if repo_dir is None:
        return _result("electronics_pinout_index", "SKIP", "未在仓库检出目录内，跳过引脚表检查")
    path = os.path.join(repo_dir, "hardware", "humanoid-a", "electronics", "core-board-h", "exports", "pinout.csv")
    if not os.path.isfile(path):
        return _result("electronics_pinout_index", "SKIP", "未找到 core-board-h/exports/pinout.csv，跳过引脚表检查")
    try:
        with open(path, encoding="utf-8", newline="") as f:
            reader = csv.reader(f)
            header = next(reader, None)
            if not header or header[0] != "ref":
                return _result("electronics_pinout_index", "FAIL", "core-board-h/exports/pinout.csv 表头异常")
            rows = sum(1 for row in reader if row)
    except OSError as e:
        return _result("electronics_pinout_index", "FAIL", f"无法读取 pinout.csv：{e}")
    if rows <= 0:
        return _result("electronics_pinout_index", "FAIL", "core-board-h/exports/pinout.csv 无数据行")
    return _result("electronics_pinout_index", "PASS", f"core-board-h/exports/pinout.csv 存在（{rows} 行引脚记录）", {"rows": rows})


def run_checks(repo_root: str | None = None, tls_pin: str | None = None, insecure_no_pin: bool = False,
               py_version=None, cwd: str | None = None) -> dict:
    repo_dir, pkg_dir = _locate_roots(repo_root=repo_root, cwd=cwd)
    checks = [
        check_python_version(py_version),
        check_stdlib_only(),
        check_manifest_digests(pkg_dir),
        check_base_radius_parity(pkg_dir),
        check_sim_safety_smoke(pkg_dir),
        check_tls_pin_policy(tls_pin=tls_pin, insecure_no_pin=insecure_no_pin),
        check_electronics_pinout_index(repo_dir),
    ]
    counts = {"pass": 0, "warn": 0, "skip": 0, "fail": 0}
    for c in checks:
        counts[c["status"].lower()] += 1
    return {"ok": counts["fail"] == 0, "summary": counts, "checks": checks}


def format_report(report: dict) -> str:
    lines = ["RWC-H1A 离线自检（doctor）"]
    for c in report["checks"]:
        lines.append(f"  [{c['status']}] {c['name']:<25} {c['message']}")
    s = report["summary"]
    lines.append(f"汇总：{s['pass']} PASS, {s['warn']} WARN, {s['skip']} SKIP, {s['fail']} FAIL")
    return "\n".join(lines)


def run_cli(args) -> int:
    report = run_checks(repo_root=args.repo_root, tls_pin=args.tls_pin, insecure_no_pin=args.insecure_no_pin)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(format_report(report))
    return 0 if report["ok"] else 1


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(prog="rwc doctor", description="离线自检与点亮前诊断（不联网、不碰硬件）")
    ap.add_argument("--json", action="store_true", help="以 JSON 格式输出")
    ap.add_argument("--repo-root", default=None, help="指定仓库根目录或 software/humanoid-a 目录")
    ap.add_argument("--tls-pin", default=None, help="校验 TLS SHA-256 指纹格式（64 位十六进制，可选 sha256:）")
    ap.add_argument("--insecure-no-pin", action="store_true", help="标记跳过 TLS 指纹固定（输出 WARN）")
    return run_cli(ap.parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())
