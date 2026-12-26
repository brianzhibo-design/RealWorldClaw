#!/usr/bin/env python3
"""Diff-aware single-command Agent Hardware PR Gate for RealWorldClaw.

Pure Python 3 standard library (zero third-party dependencies).
Discovers changed paths from git (or explicit `--files`), enforces generated-artifact
and repository hygiene red-lines, routes to the minimal complete set of real repo
verifiers, and emits deterministic JSON (`rwc.agent_pr_gate.v1`) or a copy-paste
Markdown PR verification checklist.

Examples:
  # Plan checks & enforce red-line guards on current working tree (default dry-run)
  python3 -B scripts/agent_pr_gate.py --dry-run

  # Plan against origin/main in deterministic JSON
  python3 -B scripts/agent_pr_gate.py --base origin/main --dry-run --json

  # Execute all routed checks for explicit paths and print a PR checklist
  python3 -B scripts/agent_pr_gate.py --files AGENTS.md --run --markdown
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import os
import re
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

sys.dont_write_bytecode = True

SCHEMA_ID = "rwc.agent_pr_gate.v1"
DEFAULT_REPO_ROOT = Path(__file__).resolve().parents[1]

# Constructed dynamically so this file never trips literal repository hygiene scans.
HYGIENE_LITERAL_RULES: tuple[tuple[str, str], ...] = (
    ("local_users_path", "/Users" + "/"),
    ("ai_commit_trailer", "Co-Authored-" + "By:"),
    ("banned_brand_en", "Give every " + "AI a body"),
    ("banned_brand_zh_body", "拥有" + "身体"),
    ("banned_word_qu_ti", "躯" + "体"),
    ("banned_word_di_zuo", "底" + "座"),
    ("banned_word_fu_neng", "赋" + "能"),
    ("banned_word_zhua_shou", "抓" + "手"),
)

# Files that intentionally hold hygiene-detector logic or detector test assertions.
HYGIENE_SELF_EXCLUDED_PATHS: frozenset[str] = frozenset(
    {
        "scripts/verify_agent_layer.py",
        "scripts/agent_pr_gate.py",
        "scripts/test_agent_pr_gate.py",
    }
)

# Frozen historical archive trees: skip legacy branding wording and ruff linting on archived files,
# while still strictly blocking local machine paths and AI commit trailers.
READONLY_ARCHIVE_PREFIXES: tuple[str, ...] = (
    "docs/archive/",
    "hardware/_archive/",
)
ARCHIVE_HARD_HYGIENE_RULE_IDS: frozenset[str] = frozenset(
    {
        "local_users_path",
        "ai_commit_trailer",
    }
)

GENERATED_MANIFESTS_GLOB = "software/humanoid-a/manifests/*.json"
MANIFESTS_GENERATOR = "software/humanoid-a/manifests/build_manifests.py"

GENERATED_DESCRIPTION_FILES: frozenset[str] = frozenset(
    {
        "hardware/humanoid-a/description/rwc_h1a.urdf",
        "hardware/humanoid-a/description/rwc_h1a.xml",
    }
)
DESCRIPTION_GENERATOR = "hardware/humanoid-a/description/generate_description.py"

KICAD_SCH_PREFIX = "hardware/humanoid-a/electronics/"
TEXT_SCAN_MAX_BYTES = 2 * 1024 * 1024
BINARY_EXTENSIONS: frozenset[str] = frozenset(
    {
        ".stl",
        ".png",
        ".jpg",
        ".jpeg",
        ".webp",
        ".gif",
        ".ico",
        ".pdf",
        ".zip",
        ".gz",
        ".tar",
        ".xz",
        ".wasm",
        ".bin",
        ".step",
        ".stp",
        ".3mf",
        ".glb",
        ".woff",
        ".woff2",
        ".ttf",
        ".otf",
        ".mp4",
        ".mov",
    }
)

AGENT_LAYER_EXACT: frozenset[str] = frozenset(
    {
        "AGENTS.md",
        "AGENT_TASKS.json",
        "CLAUDE.md",
        "CODEX.md",
        "docs/governance/RWC-GOVERNANCE.md",
        "scripts/verify_agent_layer.py",
    }
)

ELECTRONICS_SCH_GENERATOR_NAMES: frozenset[str] = frozenset(
    {
        "build.py",
        "build_lib.py",
        "schgen.py",
        "kicadlib.py",
        "sexp.py",
    }
)


@dataclass(frozen=True)
class PlannedCheck:
    check_id: str
    domain: str
    command: tuple[str, ...]
    cwd: str = "."
    required_script: str | None = None
    required_executable: str | None = None

    @property
    def display_command(self) -> str:
        rendered = " ".join(self.command)
        if self.cwd != ".":
            return f"(cd {self.cwd} && {rendered})"
        return rendered


def normalize_rel_path(raw: str) -> str:
    """Normalize a repository-relative path to clean POSIX form."""
    path = raw.strip().replace("\\", "/")
    while path.startswith("./"):
        path = path[2:]
    path = re.sub(r"/+", "/", path)
    return path.rstrip("/")


def _run_git_lines(repo_root: Path, args: list[str]) -> list[str]:
    proc = subprocess.run(
        ["git", *args],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        msg = proc.stderr.strip() or proc.stdout.strip() or f"git {' '.join(args)} failed"
        raise RuntimeError(msg)
    return [normalize_rel_path(line) for line in proc.stdout.splitlines() if line.strip()]


def discover_changed_files(
    repo_root: Path,
    *,
    base: str = "HEAD",
    explicit_files: list[str] | None = None,
) -> tuple[list[str], dict[str, Any]]:
    """Discover touched files from `--files` or git diff/status against `--base`."""
    if explicit_files is not None:
        cleaned = sorted({normalize_rel_path(p) for p in explicit_files if normalize_rel_path(p)})
        return cleaned, {"source": "files", "base": None, "touched_files": cleaned}

    found: set[str] = set()
    if base and base != "HEAD":
        found.update(_run_git_lines(repo_root, ["diff", "--name-only", f"{base}...HEAD"]))
    # Include staged + unstaged working tree edits against HEAD
    found.update(_run_git_lines(repo_root, ["diff", "--name-only", "HEAD"]))
    # Include untracked non-ignored files
    found.update(_run_git_lines(repo_root, ["ls-files", "--others", "--exclude-standard"]))
    cleaned = sorted(p for p in found if p)
    return cleaned, {"source": "git", "base": base, "touched_files": cleaned}


def _is_electronics_sch_generator(rel_path: str) -> bool:
    if not rel_path.startswith(KICAD_SCH_PREFIX) or not rel_path.endswith(".py"):
        return False
    name = Path(rel_path).name
    if name in ELECTRONICS_SCH_GENERATOR_NAMES:
        return True
    parts = rel_path.split("/")
    if len(parts) >= 5 and parts[4] == "tools" and not name.startswith(("verify_", "draw_", "check_")):
        return True
    return False


def _is_junk_artifact(rel_path: str) -> str | None:
    parts = rel_path.split("/")
    name = parts[-1] if parts else rel_path
    if rel_path.endswith(".kicad_prl"):
        return "KiCad local sidecar (.kicad_prl)"
    if "__pycache__" in parts or rel_path.endswith((".pyc", ".pyo")):
        return "Python bytecode cache (__pycache__/*.pyc)"
    if rel_path == "software/rust-pilot/target" or rel_path.startswith("software/rust-pilot/target/"):
        return "Cargo build directory (software/rust-pilot/target/)"
    if name == ".DS_Store":
        return "macOS Finder metadata (.DS_Store)"
    if rel_path == "frontend/.next" or rel_path.startswith("frontend/.next/"):
        return "Next.js build cache (frontend/.next/)"
    return None


def _is_readonly_archive(rel_path: str) -> bool:
    return rel_path.startswith(READONLY_ARCHIVE_PREFIXES)


def _is_hygiene_excluded(rel_path: str) -> bool:
    if rel_path in HYGIENE_SELF_EXCLUDED_PATHS:
        return True
    parts = rel_path.split("/")
    if "fixtures" in parts or "hygiene_fixture" in Path(rel_path).name:
        return True
    return False


HUNK_HEADER_RE = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")


def _added_lines_from_git_diff(repo_root: Path, base: str, rel_path: str) -> list[tuple[int, str]] | None:
    """Return `(line_no, text)` for added lines vs `base` if `rel_path` existed at `base`.

    Returns `None` when `rel_path` is newly added / untracked (caller scans full file).
    """
    exists_proc = subprocess.run(
        ["git", "cat-file", "-e", f"{base}:{rel_path}"],
        cwd=str(repo_root),
        capture_output=True,
        check=False,
    )
    if exists_proc.returncode != 0:
        return None

    diff_proc = subprocess.run(
        ["git", "diff", "-U0", base, "--", rel_path],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if diff_proc.returncode != 0:
        return None

    added: list[tuple[int, str]] = []
    new_line = 0
    in_hunk = False
    for raw_line in diff_proc.stdout.splitlines():
        if raw_line.startswith("@@ "):
            m = HUNK_HEADER_RE.match(raw_line)
            if m:
                new_line = int(m.group(1))
                in_hunk = True
            continue
        if not in_hunk:
            continue
        if raw_line.startswith("+++ ") or raw_line.startswith("--- "):
            continue
        if raw_line.startswith("+"):
            added.append((new_line, raw_line[1:]))
            new_line += 1
        elif raw_line.startswith(" "):
            new_line += 1
    return added


def _scan_text_file_hygiene(
    repo_root: Path,
    rel_path: str,
    *,
    diff_base: str | None = None,
) -> list[str]:
    if _is_hygiene_excluded(rel_path):
        return []
    full = repo_root / rel_path
    if not full.is_file():
        return []
    if full.suffix.lower() in BINARY_EXTENSIONS:
        return []
    try:
        if full.stat().st_size > TEXT_SCAN_MAX_BYTES:
            return []
        raw = full.read_bytes()
    except OSError:
        return []
    if b"\x00" in raw[:4096]:
        return []

    lines_to_scan: list[tuple[int, str]] | None = None
    if diff_base is not None:
        lines_to_scan = _added_lines_from_git_diff(repo_root, diff_base, rel_path)
    if lines_to_scan is None:
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            return []
        lines_to_scan = list(enumerate(text.splitlines(), start=1))

    rules = (
        tuple(r for r in HYGIENE_LITERAL_RULES if r[0] in ARCHIVE_HARD_HYGIENE_RULE_IDS)
        if _is_readonly_archive(rel_path)
        else HYGIENE_LITERAL_RULES
    )
    hits: list[str] = []
    for line_no, line in lines_to_scan:
        for rule_id, needle in rules:
            if needle in line:
                hits.append(f"{rel_path}:{line_no}: matched hygiene rule '{rule_id}'")
    return hits


def evaluate_guards(
    repo_root: Path,
    touched_files: list[str],
    *,
    allow_hand_edited_sch: bool = False,
    diff_base: str | None = None,
) -> list[dict[str, Any]]:
    """Evaluate all generated-artifact and repository hygiene red-line guards."""
    touched_set = set(touched_files)
    guards: list[dict[str, Any]] = []

    # 1. Single-source manifests
    bad_manifests = [
        p
        for p in touched_files
        if fnmatch.fnmatch(p, GENERATED_MANIFESTS_GLOB) and MANIFESTS_GENERATOR not in touched_set
    ]
    guards.append(
        {
            "id": "manifests_single_source",
            "ok": len(bad_manifests) == 0,
            "status": "pass" if not bad_manifests else "fail",
            "violations": [
                f"{p}: generated manifest edited without updating {MANIFESTS_GENERATOR}"
                for p in bad_manifests
            ],
        }
    )

    # 2. Single-source URDF/MJCF description
    bad_desc = [
        p
        for p in touched_files
        if p in GENERATED_DESCRIPTION_FILES and DESCRIPTION_GENERATOR not in touched_set
    ]
    guards.append(
        {
            "id": "description_single_source",
            "ok": len(bad_desc) == 0,
            "status": "pass" if not bad_desc else "fail",
            "violations": [
                f"{p}: generated URDF/MJCF edited without updating {DESCRIPTION_GENERATOR}"
                for p in bad_desc
            ],
        }
    )

    # 3. Single-source KiCad schematics under hardware/humanoid-a/electronics/
    edited_sch = [
        p
        for p in touched_files
        if p.startswith(KICAD_SCH_PREFIX) and p.endswith(".kicad_sch")
    ]
    has_sch_gen = any(_is_electronics_sch_generator(p) for p in touched_files)
    if edited_sch and not has_sch_gen:
        if allow_hand_edited_sch:
            guards.append(
                {
                    "id": "kicad_sch_single_source",
                    "ok": True,
                    "status": "waived",
                    "violations": [
                        f"{p}: waived via --allow-hand-edited-sch (verify with board verify_sch.py & ERC)"
                        for p in edited_sch
                    ],
                }
            )
        else:
            guards.append(
                {
                    "id": "kicad_sch_single_source",
                    "ok": False,
                    "status": "fail",
                    "violations": [
                        f"{p}: generated .kicad_sch edited without a generator script under "
                        f"{KICAD_SCH_PREFIX} (pass --allow-hand-edited-sch if intentional)"
                        for p in edited_sch
                    ],
                }
            )
    else:
        guards.append(
            {
                "id": "kicad_sch_single_source",
                "ok": True,
                "status": "pass",
                "violations": [],
            }
        )

    # 4. Junk / build artifacts
    junk_violations: list[str] = []
    for p in touched_files:
        reason = _is_junk_artifact(p)
        if reason is not None:
            junk_violations.append(f"{p}: forbidden artifact ({reason})")
    guards.append(
        {
            "id": "junk_artifacts",
            "ok": len(junk_violations) == 0,
            "status": "pass" if not junk_violations else "fail",
            "violations": junk_violations,
        }
    )

    # 5. Text hygiene red-lines (diff-added lines in git mode; full file for new files or --files mode)
    hygiene_violations: list[str] = []
    for p in touched_files:
        hygiene_violations.extend(_scan_text_file_hygiene(repo_root, p, diff_base=diff_base))
    guards.append(
        {
            "id": "hygiene_redlines",
            "ok": len(hygiene_violations) == 0,
            "status": "pass" if not hygiene_violations else "fail",
            "violations": hygiene_violations,
        }
    )

    return guards


def route_checks(
    repo_root: Path,
    touched_files: list[str],
    *,
    full: bool = False,
) -> tuple[list[str], list[PlannedCheck], list[dict[str, Any]]]:
    """Map touched paths to the exact minimal complete set of real repository verifiers."""
    candidates: list[PlannedCheck] = []
    seen_ids: set[str] = set()
    domains: set[str] = set()

    def add(check: PlannedCheck) -> None:
        domains.add(check.domain)
        if check.check_id not in seen_ids:
            seen_ids.add(check.check_id)
            candidates.append(check)

    def any_prefix(prefix: str) -> bool:
        return any(p == prefix.rstrip("/") or p.startswith(prefix) for p in touched_files)

    # hardware/humanoid-a/electronics/**
    if any_prefix("hardware/humanoid-a/electronics/"):
        add(
            PlannedCheck(
                check_id="electronics_verify_all",
                domain="electronics",
                command=("python3", "-B", "hardware/humanoid-a/electronics/verify_all.py"),
                required_script="hardware/humanoid-a/electronics/verify_all.py",
            )
        )
        add(
            PlannedCheck(
                check_id="electronics_verify_pcb_templates",
                domain="electronics",
                command=("python3", "-B", "hardware/humanoid-a/electronics/verify_pcb_templates.py"),
                required_script="hardware/humanoid-a/electronics/verify_pcb_templates.py",
            )
        )
        add(
            PlannedCheck(
                check_id="electronics_check_dfm_bom",
                domain="electronics",
                command=("python3", "-B", "hardware/humanoid-a/electronics/check_dfm_bom.py", "--check"),
                required_script="hardware/humanoid-a/electronics/check_dfm_bom.py",
            )
        )
        add(
            PlannedCheck(
                check_id="electronics_pcb_placement_check",
                domain="electronics",
                command=("python3", "-B", "hardware/humanoid-a/electronics/pcb_placement_check.py"),
                required_script="hardware/humanoid-a/electronics/pcb_placement_check.py",
            )
        )

    # hardware/humanoid-a/description/**
    if any_prefix("hardware/humanoid-a/description/"):
        add(
            PlannedCheck(
                check_id="description_generate_check",
                domain="description",
                command=("python3", "-B", "hardware/humanoid-a/description/generate_description.py", "--check"),
                required_script="hardware/humanoid-a/description/generate_description.py",
            )
        )
        add(
            PlannedCheck(
                check_id="description_verify",
                domain="description",
                command=("python3", "-B", "hardware/humanoid-a/description/verify_description.py"),
                required_script="hardware/humanoid-a/description/verify_description.py",
            )
        )
        add(
            PlannedCheck(
                check_id="description_verify_conventions",
                domain="description",
                command=("python3", "-B", "hardware/humanoid-a/description/verify_conventions.py", "--check"),
                required_script="hardware/humanoid-a/description/verify_conventions.py",
            )
        )

    # hardware/humanoid-a/bench-stage0/**
    if any_prefix("hardware/humanoid-a/bench-stage0/"):
        add(
            PlannedCheck(
                check_id="bench_stage0_verify",
                domain="bench-stage0",
                command=("python3", "-B", "hardware/humanoid-a/bench-stage0/verify_stage0.py"),
                required_script="hardware/humanoid-a/bench-stage0/verify_stage0.py",
            )
        )
        add(
            PlannedCheck(
                check_id="bench_stage0_drop_template_check",
                domain="bench-stage0",
                command=(
                    "python3",
                    "-B",
                    "hardware/humanoid-a/bench-stage0/analyze_drop_test.py",
                    "--template-check",
                ),
                required_script="hardware/humanoid-a/bench-stage0/analyze_drop_test.py",
            )
        )

    # hardware/humanoid-a/bumper-ring/**
    if any_prefix("hardware/humanoid-a/bumper-ring/"):
        add(
            PlannedCheck(
                check_id="bumper_ring_verify",
                domain="bumper-ring",
                command=("python3", "-B", "hardware/humanoid-a/bumper-ring/verify_bumper.py"),
                required_script="hardware/humanoid-a/bumper-ring/verify_bumper.py",
            )
        )

    # hardware/humanoid-a/calib-jig/**
    if any_prefix("hardware/humanoid-a/calib-jig/"):
        add(
            PlannedCheck(
                check_id="calib_jig_verify",
                domain="calib-jig",
                command=("python3", "-B", "hardware/humanoid-a/calib-jig/verify_calib_jig.py"),
                required_script="hardware/humanoid-a/calib-jig/verify_calib_jig.py",
            )
        )

    # hardware/humanoid-a/calc/** (plus direct doc links for STATUS/CONVENTIONS/POWER)
    if any_prefix("hardware/humanoid-a/calc/"):
        add(
            PlannedCheck(
                check_id="calc_verify_conventions",
                domain="calc",
                command=("python3", "-B", "hardware/humanoid-a/description/verify_conventions.py", "--check"),
                required_script="hardware/humanoid-a/description/verify_conventions.py",
            )
        )
        add(
            PlannedCheck(
                check_id="calc_arm_tradeoff",
                domain="calc",
                command=("python3", "-B", "hardware/humanoid-a/calc/arm_tradeoff.py", "--check"),
                required_script="hardware/humanoid-a/calc/arm_tradeoff.py",
            )
        )
        add(
            PlannedCheck(
                check_id="calc_status_conflicts",
                domain="calc",
                command=("python3", "-B", "hardware/humanoid-a/calc/status_conflicts.py", "--check"),
                required_script="hardware/humanoid-a/calc/status_conflicts.py",
            )
        )
        add(
            PlannedCheck(
                check_id="calc_power_budget",
                domain="calc",
                command=("python3", "-B", "hardware/humanoid-a/calc/power_budget.py", "--check"),
                required_script="hardware/humanoid-a/calc/power_budget.py",
            )
        )

    if any(p.startswith("hardware/humanoid-a/docs/RWC-H1A-STATUS-001") for p in touched_files):
        add(
            PlannedCheck(
                check_id="calc_status_conflicts",
                domain="calc",
                command=("python3", "-B", "hardware/humanoid-a/calc/status_conflicts.py", "--check"),
                required_script="hardware/humanoid-a/calc/status_conflicts.py",
            )
        )
    if any(p.startswith("hardware/humanoid-a/docs/RWC-H1A-CONVENTIONS-001") for p in touched_files):
        add(
            PlannedCheck(
                check_id="calc_verify_conventions",
                domain="calc",
                command=("python3", "-B", "hardware/humanoid-a/description/verify_conventions.py", "--check"),
                required_script="hardware/humanoid-a/description/verify_conventions.py",
            )
        )
    if any(p.startswith("hardware/humanoid-a/docs/RWC-H1A-POWER-001") for p in touched_files):
        add(
            PlannedCheck(
                check_id="calc_power_budget",
                domain="calc",
                command=("python3", "-B", "hardware/humanoid-a/calc/power_budget.py", "--check"),
                required_script="hardware/humanoid-a/calc/power_budget.py",
            )
        )

    # docs/design/** & hardware/render-studio/** (Style A CMF constitution + Cycles studio)
    if any_prefix("docs/design/") or any_prefix("hardware/render-studio/"):
        add(
            PlannedCheck(
                check_id="render_studio_verify",
                domain="render-studio",
                command=("python3", "-B", "hardware/render-studio/verify_render_studio.py"),
                required_script="hardware/render-studio/verify_render_studio.py",
            )
        )
        add(
            PlannedCheck(
                check_id="render_studio_ruff",
                domain="render-studio",
                command=("ruff", "check", "--no-cache", "hardware/render-studio"),
                required_executable="ruff",
            )
        )

    # hardware/humanoid-a/id-v2/** (RWC-H1A Style A exterior & CMF concept study)
    if any_prefix("hardware/humanoid-a/id-v2/"):
        add(
            PlannedCheck(
                check_id="h1a_id_v2_verify",
                domain="h1a-id-v2",
                command=("python3", "-B", "hardware/humanoid-a/id-v2/verify_id_v2.py"),
                required_script="hardware/humanoid-a/id-v2/verify_id_v2.py",
            )
        )
        add(
            PlannedCheck(
                check_id="h1a_id_v2_ruff",
                domain="h1a-id-v2",
                command=("ruff", "check", "--no-cache", "hardware/humanoid-a/id-v2"),
                required_executable="ruff",
            )
        )

    # hardware/organ-compiler/**
    if any_prefix("hardware/organ-compiler/"):
        add(
            PlannedCheck(
                check_id="organ_compiler_verify",
                domain="organ-compiler",
                command=("python3", "-B", "hardware/organ-compiler/verify_organ_compiler.py"),
                required_script="hardware/organ-compiler/verify_organ_compiler.py",
            )
        )
        add(
            PlannedCheck(
                check_id="organ_compiler_ruff",
                domain="organ-compiler",
                command=("ruff", "check", "--no-cache", "hardware/organ-compiler"),
                required_executable="ruff",
            )
        )

    # hardware/taste-module/**
    if any_prefix("hardware/taste-module/"):
        add(
            PlannedCheck(
                check_id="taste_module_verify_cad",
                domain="taste-module",
                command=("python3", "-B", "hardware/taste-module/verify_taste_cad.py"),
                required_script="hardware/taste-module/verify_taste_cad.py",
            )
        )
        if any_prefix("hardware/taste-module/signal/"):
            add(
                PlannedCheck(
                    check_id="taste_module_signal_tests",
                    domain="taste-module",
                    command=("python3", "-B", "hardware/taste-module/signal/test_flavor_signal.py"),
                    required_script="hardware/taste-module/signal/test_flavor_signal.py",
                )
            )
        if any_prefix("hardware/taste-module/probe-board/"):
            add(
                PlannedCheck(
                    check_id="taste_module_probe_board_sch",
                    domain="taste-module",
                    command=("python3", "-B", "hardware/taste-module/probe-board/tools/verify_sch.py"),
                    required_script="hardware/taste-module/probe-board/tools/verify_sch.py",
                )
            )

    # hardware/modules/<mod>/**
    module_names: set[str] = set()
    for p in touched_files:
        if p.startswith("hardware/modules/"):
            parts = p.split("/")
            if len(parts) >= 3 and parts[2]:
                module_names.add(parts[2])
    for mod in sorted(module_names):
        if mod == "_template":
            add(
                PlannedCheck(
                    check_id="module_verify_template",
                    domain="modules",
                    command=("python3", "-B", "hardware/modules/_template/verify_module.py", "--template"),
                    required_script="hardware/modules/_template/verify_module.py",
                )
            )
        else:
            mod_slug = re.sub(r"[^a-zA-Z0-9_]+", "_", mod)
            add(
                PlannedCheck(
                    check_id=f"module_verify_{mod_slug}",
                    domain="modules",
                    command=(
                        "python3",
                        "-B",
                        "hardware/modules/_template/verify_module.py",
                        f"hardware/modules/{mod}",
                    ),
                    required_script="hardware/modules/_template/verify_module.py",
                )
            )
            local_verifiers: set[str] = set()
            mod_dir = repo_root / "hardware" / "modules" / mod
            if mod_dir.is_dir():
                for script_path in sorted(mod_dir.glob("verify_*.py")):
                    if script_path.is_file():
                        local_verifiers.add(f"hardware/modules/{mod}/{script_path.name}")
            mod_prefix = f"hardware/modules/{mod}/"
            for p in touched_files:
                if p.startswith(mod_prefix):
                    rel_tail = p[len(mod_prefix) :]
                    if "/" not in rel_tail and rel_tail.startswith("verify_") and rel_tail.endswith(".py"):
                        local_verifiers.add(p)
            for rel_script in sorted(local_verifiers):
                stem_slug = re.sub(r"[^a-zA-Z0-9_]+", "_", Path(rel_script).stem)
                add(
                    PlannedCheck(
                        check_id=f"module_local_{mod_slug}_{stem_slug}",
                        domain="modules",
                        command=("python3", "-B", rel_script),
                        required_script=rel_script,
                    )
                )

    # Agent-native contributor layer (including Antigravity plugin & cross-module catalog IDs)
    if any(
        p in AGENT_LAYER_EXACT
        or p.startswith(("skills/", "plugins/antigravity/"))
        or (p.startswith("hardware/modules/") and p.endswith("/module.json"))
        for p in touched_files
    ):
        add(
            PlannedCheck(
                check_id="agent_layer_verify",
                domain="agent-layer",
                command=("python3", "-B", "scripts/verify_agent_layer.py"),
                required_script="scripts/verify_agent_layer.py",
            )
        )
    if any(p in {"scripts/agent_pr_gate.py", "scripts/test_agent_pr_gate.py"} for p in touched_files):
        add(
            PlannedCheck(
                check_id="agent_pr_gate_tests",
                domain="agent-layer",
                command=("python3", "-B", "scripts/test_agent_pr_gate.py"),
                required_script="scripts/test_agent_pr_gate.py",
            )
        )

    # software/humanoid-a/**
    if any_prefix("software/humanoid-a/"):
        add(
            PlannedCheck(
                check_id="humanoid_a_run_all",
                domain="humanoid-a-sw",
                command=("sh", "software/humanoid-a/tests/run_all.sh"),
                required_script="software/humanoid-a/tests/run_all.sh",
            )
        )

    # software/rust-pilot/**
    if any_prefix("software/rust-pilot/"):
        add(
            PlannedCheck(
                check_id="rust_pilot_unwrap_budget",
                domain="rust-pilot",
                command=("python3", "-B", "software/rust-pilot/scripts/check_unwrap_budget.py", "--check"),
                required_script="software/rust-pilot/scripts/check_unwrap_budget.py",
            )
        )
        add(
            PlannedCheck(
                check_id="rust_pilot_cargo_fmt",
                domain="rust-pilot",
                command=(
                    "cargo",
                    "fmt",
                    "--manifest-path",
                    "software/rust-pilot/Cargo.toml",
                    "--all",
                    "--",
                    "--check",
                ),
                required_script="software/rust-pilot/Cargo.toml",
            )
        )
        if full:
            add(
                PlannedCheck(
                    check_id="rust_pilot_cargo_clippy",
                    domain="rust-pilot",
                    command=(
                        "cargo",
                        "clippy",
                        "--manifest-path",
                        "software/rust-pilot/Cargo.toml",
                        "--workspace",
                        "--all-targets",
                        "--locked",
                        "--",
                        "-D",
                        "warnings",
                    ),
                    required_script="software/rust-pilot/Cargo.toml",
                )
            )
            add(
                PlannedCheck(
                    check_id="rust_pilot_cargo_test",
                    domain="rust-pilot",
                    command=(
                        "cargo",
                        "test",
                        "--manifest-path",
                        "software/rust-pilot/Cargo.toml",
                        "--workspace",
                        "--locked",
                    ),
                    required_script="software/rust-pilot/Cargo.toml",
                )
            )

    # software/organ-loop/**
    if any_prefix("software/organ-loop/"):
        add(
            PlannedCheck(
                check_id="organ_loop_tests",
                domain="organ-loop",
                command=("python3", "-B", "software/organ-loop/test_organ_loop.py"),
                required_script="software/organ-loop/test_organ_loop.py",
            )
        )
        add(
            PlannedCheck(
                check_id="organ_loop_synth_demo",
                domain="organ-loop",
                command=(
                    "python3",
                    "-B",
                    "software/organ-loop/evolution_loop.py",
                    "--synthetic-evolution-demo",
                    "--json",
                ),
                required_script="software/organ-loop/evolution_loop.py",
            )
        )
        add(
            PlannedCheck(
                check_id="organ_loop_ruff",
                domain="organ-loop",
                command=("ruff", "check", "--no-cache", "software/organ-loop"),
                required_executable="ruff",
            )
        )

    # software/bridges/**
    if any_prefix("software/bridges/"):
        add(
            PlannedCheck(
                check_id="bridges_tests",
                domain="bridges",
                command=("python3", "-B", "software/bridges/tests/test_bridges.py"),
                required_script="software/bridges/tests/test_bridges.py",
            )
        )

    # software/sim-envs/**
    if any_prefix("software/sim-envs/"):
        add(
            PlannedCheck(
                check_id="sim_envs_tests",
                domain="sim-envs",
                command=("python3", "-B", "software/sim-envs/rwc_h1a_env/test_env.py"),
                required_script="software/sim-envs/rwc_h1a_env/test_env.py",
            )
        )

    # frontend/**
    if any_prefix("frontend/"):
        add(
            PlannedCheck(
                check_id="frontend_lint",
                domain="frontend",
                command=("npm", "run", "lint"),
                cwd="frontend",
                required_script="frontend/package.json",
            )
        )
        add(
            PlannedCheck(
                check_id="frontend_typecheck",
                domain="frontend",
                command=("npx", "tsc", "--noEmit"),
                cwd="frontend",
                required_script="frontend/package.json",
            )
        )
        add(
            PlannedCheck(
                check_id="frontend_test",
                domain="frontend",
                command=("npm", "test"),
                cwd="frontend",
                required_script="frontend/package.json",
            )
        )
        if full:
            add(
                PlannedCheck(
                    check_id="frontend_build",
                    domain="frontend",
                    command=("npm", "run", "build"),
                    cwd="frontend",
                    required_script="frontend/package.json",
                )
            )

    # Python lint (ruff check --no-cache on touched existing active .py files; skip frozen archives)
    touched_py_files = sorted(
        p
        for p in touched_files
        if p.endswith(".py") and not _is_readonly_archive(p) and (repo_root / p).is_file()
    )
    if touched_py_files:
        add(
            PlannedCheck(
                check_id="python_ruff",
                domain="python-lint",
                command=("ruff", "check", "--no-cache", *touched_py_files),
                required_executable="ruff",
            )
        )

    active: list[PlannedCheck] = []
    skipped_missing: list[dict[str, Any]] = []
    for chk in candidates:
        if chk.required_script is not None and not (repo_root / chk.required_script).exists():
            skipped_missing.append(
                {
                    "id": chk.check_id,
                    "domain": chk.domain,
                    "script": chk.required_script,
                    "reason": "verifier_not_present_on_disk",
                }
            )
        elif chk.required_executable is not None and shutil.which(chk.required_executable) is None:
            skipped_missing.append(
                {
                    "id": chk.check_id,
                    "domain": chk.domain,
                    "script": chk.required_executable,
                    "reason": "executable_not_found_on_path",
                }
            )
        else:
            active.append(chk)

    return sorted(domains), active, skipped_missing


_SUMMARY_WARN_PREFIXES: tuple[str, ...] = ("WARN:", "WARNING:", "[WARN]")
_SUMMARY_PASS_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"^\[PASS\]"),
    re.compile(r"\[PASS\]$"),
    re.compile(r"\bALL CHECKS PASSED\b", re.IGNORECASE),
    re.compile(r"^PASS\b"),
    re.compile(r"^OK\b"),
)
_SUMMARY_FAIL_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"^\[FAIL\]"),
    re.compile(r"\[FAIL\]$"),
    re.compile(r"^FAIL[:\s]"),
    re.compile(r"^ERROR[:\s]"),
    re.compile(r"\bFAILED\b"),
)


def _is_warning_line(line: str) -> bool:
    return line.lstrip().upper().startswith(_SUMMARY_WARN_PREFIXES)


def _extract_summary_line(stdout: str, stderr: str, exit_code: int) -> str:
    """Prefer primary verdict lines ([PASS]/[FAIL]/ALL CHECKS PASSED/OK/ERROR) over trailing WARN lines."""
    out_lines = [line.strip() for line in stdout.splitlines() if line.strip()]
    err_lines = [line.strip() for line in stderr.splitlines() if line.strip()]
    combined = out_lines + err_lines
    if not combined:
        return ""

    if exit_code == 0:
        for stream in (out_lines, err_lines):
            for line in reversed(stream):
                if _is_warning_line(line):
                    continue
                if any(pat.search(line) for pat in _SUMMARY_PASS_PATTERNS):
                    return line
        for stream in (out_lines, combined):
            for line in reversed(stream):
                if not _is_warning_line(line):
                    return line
        return combined[-1]

    for stream in (err_lines, out_lines):
        for line in reversed(stream):
            if _is_warning_line(line):
                continue
            if any(pat.search(line) for pat in _SUMMARY_FAIL_PATTERNS):
                return line
    for stream in (err_lines, combined):
        for line in reversed(stream):
            if not _is_warning_line(line):
                return line
    return combined[-1]


def _execute_check(repo_root: Path, check: PlannedCheck) -> dict[str, Any]:
    cmd = list(check.command)
    if cmd and cmd[0] == "python3":
        cmd[0] = sys.executable

    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    run_cwd = repo_root / check.cwd

    t0 = time.monotonic()
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(run_cwd),
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        duration_ms = round((time.monotonic() - t0) * 1000.0, 1)
        exit_code = int(proc.returncode)
        summary_line = _extract_summary_line(proc.stdout, proc.stderr, exit_code)
    except FileNotFoundError as exc:
        duration_ms = round((time.monotonic() - t0) * 1000.0, 1)
        exit_code = 127
        summary_line = f"executable not found: {exc.filename or cmd[0]}"

    return {
        "executed": True,
        "ok": exit_code == 0,
        "exit_code": exit_code,
        "summary_line": summary_line,
        "_duration_ms": duration_ms,
    }


def evaluate_pr_gate(
    repo_root: Path,
    *,
    base: str = "HEAD",
    explicit_files: list[str] | None = None,
    run_checks: bool = False,
    full: bool = False,
    allow_hand_edited_sch: bool = False,
    include_timing: bool = False,
) -> dict[str, Any]:
    """Run full discovery -> red-line guards -> diff-aware check routing (and optional execution)."""
    touched_files, discovery = discover_changed_files(
        repo_root,
        base=base,
        explicit_files=explicit_files,
    )
    diff_base = discovery["base"] if discovery["source"] == "git" else None
    guards = evaluate_guards(
        repo_root,
        touched_files,
        allow_hand_edited_sch=allow_hand_edited_sch,
        diff_base=diff_base,
    )
    domains, planned, skipped_missing = route_checks(repo_root, touched_files, full=full)

    check_rows: list[dict[str, Any]] = []
    timings_ms: dict[str, float] = {}
    for chk in planned:
        row: dict[str, Any] = {
            "id": chk.check_id,
            "domain": chk.domain,
            "command": list(chk.command),
            "display_command": chk.display_command,
            "cwd": chk.cwd,
            "executed": False,
            "ok": None,
            "exit_code": None,
            "summary_line": None,
        }
        if run_checks:
            res = _execute_check(repo_root, chk)
            timings_ms[chk.check_id] = res.pop("_duration_ms")
            row.update(res)
            if include_timing:
                row["duration_ms"] = timings_ms[chk.check_id]
        check_rows.append(row)

    guard_failures = sum(1 for g in guards if not g["ok"])
    executed_count = sum(1 for c in check_rows if c["executed"])
    failed_checks = sum(1 for c in check_rows if c["executed"] and not c["ok"])
    overall_ok = (guard_failures == 0) and (failed_checks == 0)

    report: dict[str, Any] = {
        "schema": SCHEMA_ID,
        "mode": "run" if run_checks else "dry_run",
        "full": full,
        "allow_hand_edited_sch": allow_hand_edited_sch,
        "ok": overall_ok,
        "discovery": discovery,
        "guards": guards,
        "domains": domains,
        "planned_checks": check_rows,
        "skipped_missing_verifiers": skipped_missing,
        "summary": {
            "touched_file_count": len(touched_files),
            "guard_failures": guard_failures,
            "planned_check_count": len(check_rows),
            "executed_check_count": executed_count,
            "failed_check_count": failed_checks,
        },
    }
    return report


def render_human(report: dict[str, Any]) -> str:
    lines: list[str] = []
    verdict = "PASS" if report["ok"] else "FAIL"
    s = report["summary"]
    lines.append(
        f"RealWorldClaw Agent PR Gate [{verdict}] "
        f"(mode={report['mode']}, files={s['touched_file_count']}, "
        f"guards_failed={s['guard_failures']}, checks={s['planned_check_count']})"
    )

    lines.append("\nRed-Line Guards:")
    for g in report["guards"]:
        tag = g["status"].upper()
        lines.append(f"  [{tag}] {g['id']}")
        for v in g["violations"]:
            lines.append(f"         - {v}")

    lines.append("\nRouted Verifiers:")
    if not report["planned_checks"]:
        lines.append("  (none matched touched paths)")
    for chk in report["planned_checks"]:
        if not chk["executed"]:
            lines.append(f"  [PLAN] {chk['domain']}: {chk['display_command']}")
        else:
            tag = "PASS" if chk["ok"] else f"FAIL({chk['exit_code']})"
            extra = f" ({chk['duration_ms']} ms)" if "duration_ms" in chk else ""
            lines.append(f"  [{tag}] {chk['domain']}: {chk['display_command']}{extra}")
            if chk["summary_line"] and not chk["ok"]:
                lines.append(f"         - {chk['summary_line']}")

    if report["skipped_missing_verifiers"]:
        lines.append("\nDeferred Future Verifiers (not yet present on disk):")
        for sk in report["skipped_missing_verifiers"]:
            lines.append(f"  [SKIP] {sk['domain']}: {sk['script']} ({sk['reason']})")

    if report["mode"] == "dry_run" and report["planned_checks"]:
        lines.append("\nTip: pass --run to execute all planned verifiers.")
    return "\n".join(lines)


def render_markdown(report: dict[str, Any]) -> str:
    s = report["summary"]
    verdict = "PASS" if report["ok"] else "FAIL"
    lines = [
        f"## Agent Hardware PR Gate — **{verdict}**",
        "",
        f"- **Mode**: `{report['mode']}` (`full={str(report['full']).lower()}`)",
        f"- **Touched files**: `{s['touched_file_count']}` · **Domains**: "
        + (", ".join(f"`{d}`" for d in report["domains"]) if report["domains"] else "`none`"),
        "",
        "### Red-Line Guards",
    ]
    for g in report["guards"]:
        box = "x" if g["ok"] else " "
        lines.append(f"- [{box}] `{g['id']}` — **{g['status'].upper()}**")
        for v in g["violations"]:
            lines.append(f"  - {v}")

    lines.append("")
    lines.append("### Routed Verifiers")
    if not report["planned_checks"]:
        lines.append("- *(No domain verifiers matched touched paths.)*")
    for chk in report["planned_checks"]:
        if not chk["executed"]:
            lines.append(f"- [ ] `{chk['display_command']}` *(planned — run with `--run`)*")
        else:
            box = "x" if chk["ok"] else " "
            status = "PASS" if chk["ok"] else f"FAIL (exit {chk['exit_code']})"
            lines.append(f"- [{box}] `{chk['display_command']}` — **{status}**")

    if report["skipped_missing_verifiers"]:
        lines.append("")
        lines.append("### Optional Verifiers Not Present On Disk")
        for sk in report["skipped_missing_verifiers"]:
            lines.append(f"- `{sk['script']}` (`{sk['domain']}`)")
    return "\n".join(lines)


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Diff-aware single-command Agent Hardware PR Gate for RealWorldClaw."
    )
    parser.add_argument(
        "--base",
        default="HEAD",
        help="Git base ref for diff discovery (default: HEAD working tree + untracked; e.g. origin/main).",
    )
    parser.add_argument(
        "--files",
        nargs="+",
        default=None,
        help="Explicit repo-relative file paths overriding git diff discovery (deterministic CI/test mode).",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--dry-run",
        action="store_true",
        help="Plan checks and enforce red-line guards without executing subprocesses (default).",
    )
    mode.add_argument(
        "--run",
        action="store_true",
        help="Enforce red-line guards and execute every routed verifier.",
    )
    parser.add_argument(
        "--full",
        action="store_true",
        help="Include slower heavy checks (e.g. cargo clippy/test, frontend npm run build).",
    )
    parser.add_argument(
        "--allow-hand-edited-sch",
        action="store_true",
        help="Explicit escape hatch waiving direct .kicad_sch edits without a generator script change.",
    )
    fmt = parser.add_mutually_exclusive_group()
    fmt.add_argument(
        "--json",
        action="store_true",
        help=f"Emit deterministic machine-readable JSON ({SCHEMA_ID}).",
    )
    fmt.add_argument(
        "--markdown",
        action="store_true",
        help="Emit a copy-paste Markdown PR verification checklist.",
    )
    parser.add_argument(
        "--include-timing",
        action="store_true",
        help="Include wall-clock duration_ms in --json output (off by default to keep --json byte-deterministic).",
    )
    parser.add_argument(
        "--repo-root",
        type=Path,
        default=DEFAULT_REPO_ROOT,
        help=argparse.SUPPRESS,
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    repo_root = args.repo_root.resolve()
    try:
        report = evaluate_pr_gate(
            repo_root,
            base=args.base,
            explicit_files=args.files,
            run_checks=bool(args.run),
            full=bool(args.full),
            allow_hand_edited_sch=bool(args.allow_hand_edited_sch),
            include_timing=bool(args.include_timing),
        )
    except RuntimeError as exc:
        print(f"agent_pr_gate error: {exc}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    elif args.markdown:
        print(render_markdown(report))
    else:
        print(render_human(report))

    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
