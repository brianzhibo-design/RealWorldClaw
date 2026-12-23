#!/usr/bin/env python3
"""Enforce the non-test `.unwrap()` / `.expect()` / `panic!()` ratchet for `rwc-pilot`.

Scans every `.rs` file under `software/rust-pilot/crates/*/src/`, lexically stripping:
- line comments (`// ...`) and nested block comments (`/* ... */`)
- standard strings (`"..."`), byte strings (`b"..."`), raw strings (`r#"..."#`), char literals
- `#[cfg(test)]` / `#[cfg(all(test, ...))]` / `#[cfg(any(test, ...))]` items (balanced `{ ... }`)

Pure Python 3 standard library (zero third-party dependencies).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

METRICS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("unwrap", re.compile(r"\.\s*unwrap\s*\(")),
    ("expect", re.compile(r"\.\s*expect\s*\(")),
    ("panic", re.compile(r"\bpanic!\s*[\(\[\{]")),
    ("todo", re.compile(r"\btodo!\s*[\(\[\{]")),
    ("unimplemented", re.compile(r"\bunimplemented!\s*[\(\[\{]")),
)


def _strip_rust_non_code(src: str) -> str:
    """Replace comments and string/char literals with spaces while preserving line numbers."""
    n = len(src)
    out: list[str] = []
    i = 0
    while i < n:
        ch = src[i]
        # Line comment
        if ch == "/" and i + 1 < n and src[i + 1] == "/":
            while i < n and src[i] != "\n":
                out.append(" ")
                i += 1
            continue
        # Nested block comment
        if ch == "/" and i + 1 < n and src[i + 1] == "*":
            depth = 1
            out.append("  ")
            i += 2
            while i < n and depth > 0:
                if src[i] == "/" and i + 1 < n and src[i + 1] == "*":
                    depth += 1
                    out.append("  ")
                    i += 2
                elif src[i] == "*" and i + 1 < n and src[i + 1] == "/":
                    depth -= 1
                    out.append("  ")
                    i += 2
                else:
                    out.append("\n" if src[i] == "\n" else " ")
                    i += 1
            continue
        # Raw string literal: r"...", r#"..."#, br#"..."#
        if ch in ("r", "b"):
            raw_start = i
            j = i + 1
            if ch == "b" and j < n and src[j] == "r":
                j += 1
            elif ch == "b":
                j = -1
            if j != -1:
                hashes = 0
                while j < n and src[j] == "#":
                    hashes += 1
                    j += 1
                if j < n and src[j] == '"' and (raw_start == 0 or not (src[raw_start - 1].isalnum() or src[raw_start - 1] == "_")):
                    out.append(" " * (j - raw_start + 1))
                    i = j + 1
                    closing = '"' + ("#" * hashes)
                    end = src.find(closing, i)
                    if end == -1:
                        end = n
                    for k in range(i, min(end + len(closing), n)):
                        out.append("\n" if src[k] == "\n" else " ")
                    i = min(end + len(closing), n)
                    continue
        # Standard string literal
        if ch == '"':
            out.append(" ")
            i += 1
            while i < n:
                if src[i] == "\\":
                    out.append(" ")
                    i += 1
                    if i < n:
                        out.append("\n" if src[i] == "\n" else " ")
                        i += 1
                elif src[i] == '"':
                    out.append(" ")
                    i += 1
                    break
                else:
                    out.append("\n" if src[i] == "\n" else " ")
                    i += 1
            continue
        # Char literal (avoid stripping lifetimes like `'a` or `'static`)
        if ch == "'" and i + 2 < n:
            if src[i + 1] == "\\" and i + 3 < n:
                end_q = src.find("'", i + 2)
                if end_q != -1 and end_q - i <= 10 and "\n" not in src[i:end_q]:
                    out.append(" " * (end_q - i + 1))
                    i = end_q + 1
                    continue
            elif src[i + 2] == "'" and src[i + 1] != "\n":
                out.append("   ")
                i += 3
                continue
        out.append(ch)
        i += 1
    return "".join(out)


_CFG_TEST_RE = re.compile(
    r"#\s*\[\s*cfg\s*\(\s*(?:test|(?:all|any)\s*\([^)]*\btest\b[^)]*\))\s*\)\s*\]"
)


def _strip_cfg_test_items(code: str) -> str:
    """Mask out items annotated with `#[cfg(test)]` / `#[cfg(all(test, ...))]`, preserving lines."""
    chars = list(code)
    n = len(chars)
    pos = 0
    while True:
        m = _CFG_TEST_RE.search(code, pos)
        if not m:
            break
        start = m.start()
        i = m.end()
        # Advance past subsequent attributes/whitespace/tokens until item body `{ ... }` or `;`.
        while i < n:
            if chars[i] == "{":
                depth = 1
                i += 1
                while i < n and depth > 0:
                    if chars[i] == "{":
                        depth += 1
                    elif chars[i] == "}":
                        depth -= 1
                    i += 1
                break
            if chars[i] == ";":
                i += 1
                break
            i += 1
        for k in range(start, min(i, n)):
            if chars[k] != "\n":
                chars[k] = " "
        pos = i
    return "".join(chars)


def scan_workspace(pilot_root: Path) -> tuple[dict[str, dict[str, int]], list[dict[str, Any]]]:
    crates_dir = pilot_root / "crates"
    totals: dict[str, dict[str, int]] = {}
    hits: list[dict[str, Any]] = []
    for crate_dir in sorted(crates_dir.iterdir()):
        src_dir = crate_dir / "src"
        if not src_dir.is_dir():
            continue
        crate_counts = {name: 0 for name, _ in METRICS}
        for rs_file in sorted(src_dir.rglob("*.rs")):
            raw = rs_file.read_text(encoding="utf-8")
            cleaned = _strip_cfg_test_items(_strip_rust_non_code(raw))
            raw_lines = raw.splitlines()
            for lineno, line in enumerate(cleaned.splitlines(), start=1):
                for metric_name, rx in METRICS:
                    matches = list(rx.finditer(line))
                    if matches:
                        crate_counts[metric_name] += len(matches)
                        snippet = raw_lines[lineno - 1].strip() if lineno - 1 < len(raw_lines) else ""
                        hits.append(
                            {
                                "crate": crate_dir.name,
                                "file": str(rs_file.relative_to(pilot_root)),
                                "line": lineno,
                                "metric": metric_name,
                                "count": len(matches),
                                "code": snippet,
                            }
                        )
        totals[crate_dir.name] = crate_counts
    return totals, hits


def main(argv: list[str] | None = None) -> int:
    default_root = Path(__file__).resolve().parent.parent
    parser = argparse.ArgumentParser(
        description="Check non-test Rust .unwrap()/.expect()/panic!() counts against .unwrap-budget.json."
    )
    parser.add_argument(
        "--pilot-root",
        type=Path,
        default=default_root,
        help="Path to software/rust-pilot workspace root",
    )
    parser.add_argument(
        "--budget",
        type=Path,
        default=None,
        help="Path to .unwrap-budget.json (default: <pilot-root>/.unwrap-budget.json)",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Exit non-zero if any crate exceeds its locked budget",
    )
    parser.add_argument("--json", action="store_true", help="Emit JSON report")
    args = parser.parse_args(argv)

    budget_path = args.budget or (args.pilot_root / ".unwrap-budget.json")
    budget_doc = json.loads(budget_path.read_text(encoding="utf-8"))
    budget_crates: dict[str, dict[str, int]] = budget_doc.get("crates", {})

    actual, hits = scan_workspace(args.pilot_root)
    violations: list[str] = []
    for crate_name, counts in sorted(actual.items()):
        if crate_name not in budget_crates:
            violations.append(f"crate '{crate_name}' missing from {budget_path.name}")
            continue
        limits = budget_crates[crate_name]
        for metric_name, count in counts.items():
            limit = int(limits.get(metric_name, 0))
            if count > limit:
                violations.append(
                    f"{crate_name}.{metric_name}: actual {count} > budget {limit}"
                )

    report = {
        "ok": len(violations) == 0,
        "budget_file": str(budget_path.name),
        "actual": actual,
        "budget": budget_crates,
        "violations": violations,
        "hits": hits,
    }

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print("rwc-pilot non-test panic/unwrap budget check:")
        for crate_name, counts in sorted(actual.items()):
            lim = budget_crates.get(crate_name, {})
            summary = "  ".join(
                f"{m}={counts[m]}/{lim.get(m, 0)}" for m, _ in METRICS
            )
            print(f"  {crate_name:10s}  {summary}")
        if violations:
            print("VIOLATIONS:", file=sys.stderr)
            for v in violations:
                print(f"  - {v}", file=sys.stderr)
        else:
            print("STATUS: PASS (all crates within locked budget; 0 unwrap / 0 panic)")

    if args.check and violations:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
