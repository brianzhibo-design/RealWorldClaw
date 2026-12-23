"""Unified CI-ready verifier for all 10 RWC-H1A KiCad 10 schematic projects (stdlib only).

Run (CI default — stdlib only, no KiCad required):
    python3 -B hardware/humanoid-a/electronics/verify_all.py

Run with real KiCad 10 ERC / PDF export (requires kicad-cli >= 10):
    python3 -B hardware/humanoid-a/electronics/verify_all.py --erc
    python3 -B hardware/humanoid-a/electronics/verify_all.py --export-pdfs
    python3 -B hardware/humanoid-a/electronics/verify_all.py --erc --erc-boards core-board-h power-board

Checks:
  1. Executes tools/verify_sch.py across all 10 H1A board projects via `sys.executable -B`.
  2. Confirms zero __pycache__ / *.pyc / .DS_Store / *.kicad_prl files under
     hardware/humanoid-a/electronics/ and hardware/core-board/ (if present).
  3. Confirms all 10 exported schematic PDFs (exports/<board>-schematic.pdf) exist,
     start with %PDF-, end with %%EOF, and match expected sheet counts (22 pages total).
  4. Confirms every project lib/*.kicad_sym whose lib/README.md cites CC BY-SA 4.0 is listed
     in BOTH the English and Chinese tables of repository root LICENSING.md.
  5. Confirms hardware/humanoid-a/electronics/README.md references all 10 project directories,
     all 10 PDF schematics, and RWC-H1A-HARNESS-001_针到针线束总表.md, with zero broken links.
  6. Confirms every qty > 0 harness code in hardware/humanoid-a/bom/cables.csv appears in
     RWC-H1A-HARNESS-001_针到针线束总表.md and that HARNESS-001 has zero broken relative links.
  7. Optional (--export-pdfs): regenerates exports/<board>-schematic.pdf via `kicad-cli sch export pdf`.
  8. Optional (--erc): runs `kicad-cli sch erc --severity-all --exit-code-violations` on
     selected boards (defaults to ERC_READY_BOARDS) and requires 0 errors and 0 warnings.
"""
import argparse
import csv
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True

ELEC_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.normpath(os.path.join(ELEC_DIR, "..", "..", ".."))
CORE_BOARD_DIR = os.path.join(REPO_ROOT, "hardware", "core-board")
LICENSING_PATH = os.path.join(REPO_ROOT, "LICENSING.md")
README_PATH = os.path.join(ELEC_DIR, "README.md")
HARNESS_FILE = "RWC-H1A-HARNESS-001_针到针线束总表.md"
HARNESS_PATH = os.path.join(ELEC_DIR, HARNESS_FILE)
CABLES_CSV_PATH = os.path.join(REPO_ROOT, "hardware", "humanoid-a", "bom", "cables.csv")

BOARDS = [
    "core-board-h",
    "power-board",
    "port-boards-ab",
    "arm-board",
    "head-board",
    "base-board-a",
    "hand-p1-board",
    "hand-v1-board",
    "passive-id-board",
    "guard-board",
]

ERC_READY_BOARDS = list(BOARDS)

EXPECTED_PDF_PAGES = {
    "core-board-h": 9,
    "power-board": 1,
    "port-boards-ab": 3,
    "arm-board": 1,
    "head-board": 1,
    "base-board-a": 1,
    "hand-p1-board": 1,
    "hand-v1-board": 1,
    "passive-id-board": 1,
    "guard-board": 3,
}

KICAD_CLI_FALLBACKS = [
    "/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli",
    "/usr/bin/kicad-cli",
    "/usr/local/bin/kicad-cli",
]


def _find_kicad_cli():
    found = shutil.which("kicad-cli")
    if found:
        return found
    for cand in KICAD_CLI_FALLBACKS:
        if os.path.isfile(cand) and os.access(cand, os.X_OK):
            return cand
    return None


def _run_erc(kicad_cli, board):
    sch = os.path.join(ELEC_DIR, board, board + ".kicad_sch")
    if not os.path.isfile(sch):
        return {"board": board, "ok": False, "errors": -1, "warnings": -1,
                "rc": -1, "detail": "missing %s" % sch}
    fd, tmp_json = tempfile.mkstemp(prefix="rwc-erc-%s-" % board, suffix=".json")
    os.close(fd)
    prl_path = os.path.join(ELEC_DIR, board, board + ".kicad_prl")
    had_prl = os.path.exists(prl_path)
    try:
        proc = subprocess.run(
            [
                kicad_cli, "sch", "erc",
                "--severity-all", "--exit-code-violations",
                "--format", "json", "--output", tmp_json,
                sch,
            ],
            capture_output=True,
            text=True,
            cwd=REPO_ROOT,
            check=False,
        )
        errs = warns = 0
        types = {}
        if os.path.isfile(tmp_json) and os.path.getsize(tmp_json) > 0:
            rep = json.load(open(tmp_json, encoding="utf-8"))
            for sh in rep.get("sheets", []):
                for v in sh.get("violations", []):
                    sev = v.get("severity", "")
                    if sev == "error":
                        errs += 1
                    elif sev == "warning":
                        warns += 1
                    k = "%s:%s" % (sev, v.get("type", "unknown"))
                    types[k] = types.get(k, 0) + 1
        ok = proc.returncode == 0 and errs == 0 and warns == 0
        detail = ", ".join("%s=%d" % (k, types[k]) for k in sorted(types)) if types else "clean"
        return {
            "board": board,
            "ok": ok,
            "errors": errs,
            "warnings": warns,
            "rc": proc.returncode,
            "detail": detail,
        }
    finally:
        if os.path.exists(tmp_json):
            os.remove(tmp_json)
        if not had_prl and os.path.exists(prl_path):
            os.remove(prl_path)


def _run_board(board):
    script = os.path.join(ELEC_DIR, board, "tools", "verify_sch.py")
    if not os.path.isfile(script):
        return {"board": board, "ok": False, "err": "missing tools/verify_sch.py", "out": ""}
    proc = subprocess.run(
        [sys.executable, "-B", script],
        capture_output=True,
        text=True,
        cwd=REPO_ROOT,
        check=False,
    )
    out = (proc.stdout or "") + (proc.stderr or "")
    m_cnt = re.search(r"components=(\d+)\s+nets=(\d+)", out)
    m_tbd = re.search(r"TBD-PINOUT lib_ids=(\d+)\s+\(instances=(\d+)\)", out)
    m_res = re.search(r"result:\s+(PASS|FAIL)\s+\((\d+)\s+errors,\s+(\d+)\s+warnings\)", out)
    return {
        "board": board,
        "ok": proc.returncode == 0 and bool(m_res) and m_res.group(1) == "PASS",
        "components": int(m_cnt.group(1)) if m_cnt else 0,
        "nets": int(m_cnt.group(2)) if m_cnt else 0,
        "tbd_syms": int(m_tbd.group(1)) if m_tbd else 0,
        "tbd_insts": int(m_tbd.group(2)) if m_tbd else 0,
        "errors": int(m_res.group(2)) if m_res else -1,
        "warnings": int(m_res.group(3)) if m_res else -1,
        "rc": proc.returncode,
        "out": out,
    }


def _export_pdf(kicad_cli, board):
    rel_sch = os.path.join("hardware", "humanoid-a", "electronics", board, board + ".kicad_sch")
    rel_pdf = os.path.join("hardware", "humanoid-a", "electronics", board, "exports", board + "-schematic.pdf")
    abs_sch = os.path.join(REPO_ROOT, rel_sch)
    abs_pdf = os.path.join(REPO_ROOT, rel_pdf)
    if not os.path.isfile(abs_sch):
        return {"board": board, "ok": False, "rc": -1, "bytes": 0, "pages": 0, "detail": "missing %s" % rel_sch}
    os.makedirs(os.path.dirname(abs_pdf), exist_ok=True)
    prl_path = os.path.join(ELEC_DIR, board, board + ".kicad_prl")
    had_prl = os.path.exists(prl_path)
    try:
        proc = subprocess.run(
            [kicad_cli, "sch", "export", "pdf", "--output", rel_pdf, rel_sch],
            capture_output=True,
            text=True,
            cwd=REPO_ROOT,
            check=False,
        )
        size = os.path.getsize(abs_pdf) if os.path.isfile(abs_pdf) else 0
        pages = _pdf_page_count(abs_pdf) if size > 0 else 0
        ok = proc.returncode == 0 and size > 1024 and pages == EXPECTED_PDF_PAGES.get(board, pages)
        detail = "ok" if ok else (proc.stderr or proc.stdout or "export failed").strip()
        return {"board": board, "ok": ok, "rc": proc.returncode, "bytes": size, "pages": pages, "detail": detail}
    finally:
        if not had_prl and os.path.exists(prl_path):
            os.remove(prl_path)


def _pdf_page_count(pdf_path):
    raw = open(pdf_path, "rb").read()
    return len(re.findall(rb"/Type\s*/Page(?![sA-Za-z])", raw))


def _check_pdfs():
    issues = []
    verified = 0
    total_pages = 0
    total_bytes = 0
    for board in BOARDS:
        pdf_path = os.path.join(ELEC_DIR, board, "exports", board + "-schematic.pdf")
        rel = os.path.relpath(pdf_path, REPO_ROOT).replace(os.sep, "/")
        if not os.path.isfile(pdf_path):
            issues.append("missing schematic PDF: %s" % rel)
            continue
        raw = open(pdf_path, "rb").read()
        size = len(raw)
        if size <= 1024:
            issues.append("schematic PDF too small (%d B): %s" % (size, rel))
            continue
        if not raw.startswith(b"%PDF-"):
            issues.append("schematic PDF missing %%PDF- header: %s" % rel)
            continue
        if not raw.rstrip().endswith(b"%%EOF"):
            issues.append("schematic PDF missing %%%%EOF trailer: %s" % rel)
            continue
        pages = len(re.findall(rb"/Type\s*/Page(?![sA-Za-z])", raw))
        exp_pages = EXPECTED_PDF_PAGES.get(board, 1)
        if pages != exp_pages:
            issues.append("schematic PDF page count mismatch on %s: got %d, expected %d" % (rel, pages, exp_pages))
            continue
        verified += 1
        total_pages += pages
        total_bytes += size
    return issues, (verified, len(BOARDS), total_pages, total_bytes)


def _check_pycache():
    bad = []
    for root in (ELEC_DIR, CORE_BOARD_DIR):
        if not os.path.isdir(root):
            continue
        for dp, dns, fns in os.walk(root):
            for d in sorted(dns):
                if d == "__pycache__":
                    bad.append(os.path.relpath(os.path.join(dp, d), REPO_ROOT))
            for fn in sorted(fns):
                if fn.endswith(".pyc") or fn == ".DS_Store" or fn.endswith(".kicad_prl"):
                    bad.append(os.path.relpath(os.path.join(dp, fn), REPO_ROOT))
    return bad


def _check_licensing():
    if not os.path.isfile(LICENSING_PATH):
        return ["missing root LICENSING.md"]
    txt = open(LICENSING_PATH, encoding="utf-8").read()
    m_en = re.search(r"^##\s+English\b(.*?)(?=^##\s+|\Z)", txt, re.M | re.S)
    m_zh = re.search(r"^##\s+中文\b(.*?)(?=^##\s+|\Z)", txt, re.M | re.S)
    if not m_en or not m_zh:
        return ["LICENSING.md missing '## English' or '## 中文' section"]
    en_sec, zh_sec = m_en.group(1), m_zh.group(1)
    issues = []
    checked = 0
    for board in BOARDS:
        lib_readme = os.path.join(ELEC_DIR, board, "lib", "README.md")
        if not os.path.isfile(lib_readme):
            issues.append("missing %s/lib/README.md" % board)
            continue
        if "CC BY-SA 4.0" not in open(lib_readme, encoding="utf-8").read():
            continue
        syms = sorted(glob.glob(os.path.join(ELEC_DIR, board, "lib", "*.kicad_sym")))
        if not syms:
            issues.append("%s/lib/README.md cites CC BY-SA 4.0 but no .kicad_sym found" % board)
            continue
        for sp in syms:
            rel = os.path.relpath(sp, REPO_ROOT).replace(os.sep, "/")
            checked += 1
            if rel not in en_sec:
                issues.append("LICENSING.md English table missing %s" % rel)
            if rel not in zh_sec:
                issues.append("LICENSING.md 中文 table missing %s" % rel)
    return issues, checked


def _check_readme():
    if not os.path.isfile(README_PATH):
        return ["missing electronics/README.md"]
    txt = open(README_PATH, encoding="utf-8").read()
    issues = []
    for board in BOARDS:
        if (board + "/") not in txt:
            issues.append("electronics/README.md missing reference to %s/" % board)
        pdf_rel = "%s/exports/%s-schematic.pdf" % (board, board)
        if pdf_rel not in txt:
            issues.append("electronics/README.md missing link to %s" % pdf_rel)
    if HARNESS_FILE not in txt:
        issues.append("electronics/README.md missing reference to %s" % HARNESS_FILE)
    for m in re.finditer(r"\[[^\]]*\]\(([^)]+)\)", txt):
        tgt = m.group(1).split("#", 1)[0].strip()
        if not tgt or tgt.startswith(("http://", "https://", "mailto:")):
            continue
        resolved = os.path.normpath(os.path.join(ELEC_DIR, tgt))
        if not os.path.exists(resolved):
            issues.append("electronics/README.md broken link: %s" % tgt)
    return issues


def _check_harness():
    issues = []
    if not os.path.isfile(CABLES_CSV_PATH):
        return ["missing hardware/humanoid-a/bom/cables.csv"], (0, 0, 0, 0, 0)
    if not os.path.isfile(HARNESS_PATH):
        return ["missing electronics/%s" % HARNESS_FILE], (0, 0, 0, 0, 0)
    with open(CABLES_CSV_PATH, encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    total_rows = len(rows)
    total_pcs = sum(int(r["数量"]) for r in rows)
    active = [r["编号"].strip() for r in rows if int(r["数量"]) > 0]
    txt = open(HARNESS_PATH, encoding="utf-8").read()
    covered = 0
    for code in active:
        if re.search(r"(?<![0-9A-Za-z_])" + re.escape(code) + r"(?![0-9A-Za-z_])", txt):
            covered += 1
        else:
            issues.append("%s missing active harness code %s (qty > 0)" % (HARNESS_FILE, code))
    links_checked = 0
    for m in re.finditer(r"\[[^\]]*\]\(([^)]+)\)", txt):
        tgt = m.group(1).split("#", 1)[0].strip()
        if not tgt or tgt.startswith(("http://", "https://", "mailto:")):
            continue
        links_checked += 1
        resolved = os.path.normpath(os.path.join(ELEC_DIR, tgt))
        if not os.path.exists(resolved):
            issues.append("%s broken link: %s" % (HARNESS_FILE, tgt))
    return issues, (covered, len(active), total_rows, total_pcs, links_checked)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Verify all 10 RWC-H1A KiCad 10 schematic projects.")
    ap.add_argument(
        "--erc",
        action="store_true",
        help="Also run real `kicad-cli sch erc --severity-all --exit-code-violations` on ERC-ready boards.",
    )
    ap.add_argument(
        "--erc-boards",
        nargs="+",
        choices=BOARDS,
        default=None,
        help="Subset of boards to run KiCad ERC on (implies --erc; defaults to %s)." % ", ".join(ERC_READY_BOARDS),
    )
    ap.add_argument(
        "--export-pdfs",
        action="store_true",
        help="Regenerate exports/<board>-schematic.pdf for all 10 boards via `kicad-cli sch export pdf` before verifying.",
    )
    args = ap.parse_args(argv)
    run_erc = args.erc or (args.erc_boards is not None)
    erc_boards = args.erc_boards if args.erc_boards is not None else list(ERC_READY_BOARDS)

    failures = []
    if args.export_pdfs:
        kicad_cli = _find_kicad_cli()
        if not kicad_cli:
            failures.append("--export-pdfs requested but kicad-cli was not found in PATH or standard install locations")
        else:
            ver_p = subprocess.run([kicad_cli, "--version"], capture_output=True, text=True, check=False)
            ver = (ver_p.stdout or "").strip() or "unknown"
            print("KiCad PDF export (%s, %d boards):" % (ver, len(BOARDS)))
            for b in BOARDS:
                pr = _export_pdf(kicad_cli, b)
                print("  %-18s %7d B  %2d pages  %s" % (
                    pr["board"], pr["bytes"], pr["pages"], "OK" if pr["ok"] else "FAIL",
                ))
                if not pr["ok"]:
                    failures.append("KiCad PDF export failed on %s (rc=%d: %s)" % (pr["board"], pr["rc"], pr["detail"]))

    results = [_run_board(b) for b in BOARDS]
    print("%-18s %5s %5s %10s %4s %5s  %s" % ("Board", "Comp", "Nets", "TBD(s/i)", "Err", "Warn", "Status"))
    print("-" * 64)
    tot_c = tot_n = tot_ts = tot_ti = tot_e = tot_w = 0
    for r in results:
        if "err" in r:
            print("%-18s %5s %5s %10s %4s %5s  FAIL (%s)" % (r["board"], "-", "-", "-", "-", "-", r["err"]))
            continue
        tot_c += r["components"]
        tot_n += r["nets"]
        tot_ts += r["tbd_syms"]
        tot_ti += r["tbd_insts"]
        tot_e += max(r["errors"], 0)
        tot_w += max(r["warnings"], 0)
        print("%-18s %5d %5d %4d / %-4d %4d %5d  %s" % (
            r["board"], r["components"], r["nets"], r["tbd_syms"], r["tbd_insts"],
            r["errors"], r["warnings"], "PASS" if r["ok"] else "FAIL",
        ))
    print("-" * 64)
    passed = sum(1 for r in results if r["ok"])
    print("%-18s %5d %5d %4d / %-4d %4d %5d  %d/%d PASS" % (
        "TOTAL", tot_c, tot_n, tot_ts, tot_ti, tot_e, tot_w, passed, len(BOARDS),
    ))
    print("NOTE: TBD(s/i) sums per-board symbol-library definitions and total schematic instances.")

    for r in results:
        if not r["ok"]:
            failures.append("board %s failed:\n%s" % (r["board"], r.get("out", r.get("err", "")).strip()))

    pdf_issues, (p_ok, p_tot, p_pages, p_bytes) = _check_pdfs()
    print(
        "schematic PDFs: %d/%d verified (%d pages, %.1f KiB), %d issues"
        % (p_ok, p_tot, p_pages, p_bytes / 1024.0, len(pdf_issues))
    )
    failures.extend(pdf_issues)

    stray = _check_pycache()
    print("pycache/stray: %d" % len(stray))
    for s in stray:
        failures.append("stray file/dir: %s" % s)

    lic_res = _check_licensing()
    if isinstance(lic_res, tuple):
        lic_issues, lic_checked = lic_res
    else:
        lic_issues, lic_checked = lic_res, 0
    print("licensing CC BY-SA 4.0 check: %d .kicad_sym verified, %d issues" % (lic_checked, len(lic_issues)))
    failures.extend(lic_issues)

    rm_issues = _check_readme()
    print("electronics/README.md check: %d boards indexed, %d issues" % (len(BOARDS), len(rm_issues)))
    failures.extend(rm_issues)

    h_issues, (h_cov, h_act, h_rows, h_pcs, h_links) = _check_harness()
    print(
        "HARNESS-001 check: %d/%d active cables (cables.csv %d rows, %d pcs), %d links verified, %d issues"
        % (h_cov, h_act, h_rows, h_pcs, h_links, len(h_issues))
    )
    failures.extend(h_issues)

    if run_erc:
        kicad_cli = _find_kicad_cli()
        if not kicad_cli:
            failures.append("--erc requested but kicad-cli was not found in PATH or standard install locations")
        else:
            ver_p = subprocess.run([kicad_cli, "--version"], capture_output=True, text=True, check=False)
            ver = (ver_p.stdout or "").strip() or "unknown"
            print("KiCad ERC (%s, %d boards):" % (ver, len(erc_boards)))
            for b in erc_boards:
                er = _run_erc(kicad_cli, b)
                print("  %-18s %2d errors, %2d warnings  %s (%s)" % (
                    er["board"], er["errors"], er["warnings"], "PASS" if er["ok"] else "FAIL", er["detail"],
                ))
                if not er["ok"]:
                    failures.append("KiCad ERC failed on %s (rc=%d, %de/%dw: %s)" % (
                        er["board"], er["rc"], er["errors"], er["warnings"], er["detail"],
                    ))

    if failures:
        print("\nFAILURES:")
        for f in failures:
            print("  - " + f)
        return 1
    print("\nALL CHECKS PASSED (%d/%d boards, 0 errors)." % (passed, len(BOARDS)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
