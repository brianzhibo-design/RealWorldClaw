#!/usr/bin/env python3
"""Zero-dependency CI validator for the RealWorldClaw Agent-Native contributor layer.

Verifies:
1. `AGENT_TASKS.json` schema (`rwc.agent_tasks.v1`), unique IDs, valid enums, and
   existence of every repo-relative path listed in `inputs` (and referenced script
   paths in `verification_commands`).
2. `AGENTS.md`, `skills/rwc-contributor/SKILL.md`, and `hardware/modules/_template/README.md`:
   existence, valid SKILL.md YAML frontmatter, zero banned phrases / local paths,
   and existence of every relative markdown link and backtick repo path reference.
3. `hardware/modules/_template/verify_module.py`:
   - passes with `--template`
   - rejects `template_only=true` without `--template`
   - packs a 96-byte EEPROM identity record that parses cleanly via
     `software/humanoid-a/rwc_h1a/ident.py::parse_record()`.

Pure Python 3 standard library.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

EXPECTED_TASKS_SCHEMA = "rwc.agent_tasks.v1"

ALLOWED_DOMAINS = {
    "firmware",
    "electronics",
    "hardware-cad",
    "simulation",
    "rust-pilot",
    "module-ecosystem",
    "taste-smell",
    "docs-qa",
}
ALLOWED_DIFFICULTIES = {"easy", "medium", "hard"}
ALLOWED_STATUSES = {"open", "in_progress", "blocked", "done"}

TASK_ID_RE = re.compile(r"^rwc-task-[0-9]{2,}$")
MD_LINK_RE = re.compile(r"\[[^\]]*\]\(([^)]+)\)")
BACKTICK_RE = re.compile(r"`([^`\n]+)`")

REPO_PREFIXES = (
    "archive/",
    "hardware/",
    "software/",
    "docs/",
    "scripts/",
    "skills/",
    "skill/",
    "specs/",
    "schemas/",
    "tools/",
    "platform/",
    "plugins/",
    "frontend/",
    "mcp/",
    "cli/",
    ".github/",
)
ROOT_REPO_FILES = {
    "AGENTS.md",
    "AGENT_TASKS.json",
    "CLAUDE.md",
    "CODEX.md",
    "CONTRIBUTING.md",
    "DECISIONS.md",
    "LICENSING.md",
    "LICENSE",
    "NOTICE",
    "README.md",
    "README.zh-CN.md",
}

# Constructed dynamically so this script does not trip its own literal scan.
# Note: Founder mission ("Give every AI a body" / Chinese equivalent) is explicitly permitted per DECISIONS.md.
BANNED_LITERAL_PHRASES: tuple[str, ...] = (
    "躯" + "体",
    "底" + "座",
    "赋" + "能",
    "抓" + "手",
    "/Users" + "/",
    "/private" + "/tmp",
    "scratch" + "pad",
)
INTERNAL_REVIEW_ID_RE = re.compile(r"\b[ABC]-[0-9]{2}\b")


def _extract_repo_path_from_token(token: str) -> str | None:
    """Return a clean repo-relative path if `token` is a concrete repo path reference."""
    cand = token.strip().strip("'\"")
    if not cand or " " in cand:
        return None
    if any(ch in cand for ch in ("*", "<", ">", "{", "}", "$", "|")):
        return None
    if cand.startswith(("http://", "https://", "mailto:", "#")):
        return None
    cand = cand.split("#", 1)[0]
    if "::" in cand:
        cand = cand.split("::", 1)[0]
    if ":" in cand:
        head, tail = cand.rsplit(":", 1)
        if tail.isdigit() or re.match(r"^\d+-\d+$", tail):
            cand = head
    if not cand:
        return None
    if cand in ROOT_REPO_FILES:
        return cand
    if cand.startswith(REPO_PREFIXES):
        return cand.rstrip("/")
    return None


def _check_hygiene(repo_root: Path, rel_paths: list[str]) -> list[str]:
    errs: list[str] = []
    for rel in rel_paths:
        p = repo_root / rel
        if not p.is_file():
            continue
        text = p.read_text(encoding="utf-8")
        for lineno, line in enumerate(text.splitlines(), start=1):
            for phrase in BANNED_LITERAL_PHRASES:
                if phrase in line:
                    errs.append(f"{rel}:{lineno}: banned phrase {phrase!r}")
            if INTERNAL_REVIEW_ID_RE.search(line):
                errs.append(f"{rel}:{lineno}: internal review ID pattern detected")
    return errs


def _check_markdown_paths(repo_root: Path, rel_md: str) -> tuple[int, list[str]]:
    md_path = repo_root / rel_md
    if not md_path.is_file():
        return 0, [f"Missing required markdown file: {rel_md}"]
    text = md_path.read_text(encoding="utf-8")
    checked = 0
    errs: list[str] = []

    # 1. Markdown links [label](target)
    for m in MD_LINK_RE.finditer(text):
        target = m.group(1).strip().split("#", 1)[0]
        if not target or target.startswith(("http://", "https://", "mailto:")):
            continue
        if any(ch in target for ch in ("<", ">", "*")):
            continue
        resolved = (md_path.parent / target).resolve()
        checked += 1
        try:
            resolved.relative_to(repo_root.resolve())
        except ValueError:
            errs.append(f"{rel_md}: link escapes repo root: {target}")
            continue
        if not resolved.exists():
            errs.append(f"{rel_md}: broken markdown link: {target}")

    # 2. Inline backtick repo path references
    for m in BACKTICK_RE.finditer(text):
        token = m.group(1).strip()
        repo_rel = _extract_repo_path_from_token(token)
        if repo_rel is None:
            continue
        checked += 1
        if not (repo_root / repo_rel).exists():
            errs.append(f"{rel_md}: missing backtick repo path: `{token}` -> {repo_rel}")

    return checked, errs


def _check_skill_frontmatter(repo_root: Path, rel_skill: str) -> list[str]:
    p = repo_root / rel_skill
    if not p.is_file():
        return [f"Missing skill file: {rel_skill}"]
    lines = p.read_text(encoding="utf-8").splitlines()
    if not lines or lines[0].strip() != "---":
        return [f"{rel_skill}: missing opening YAML frontmatter '---'"]
    end_idx = -1
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            end_idx = i
            break
    if end_idx == -1:
        return [f"{rel_skill}: missing closing YAML frontmatter '---'"]

    meta: dict[str, str] = {}
    for line in lines[1:end_idx]:
        if ":" in line:
            k, v = line.split(":", 1)
            meta[k.strip()] = v.strip().strip("'\"")

    errs: list[str] = []
    if meta.get("name") != "rwc-contributor":
        errs.append(f"{rel_skill}: frontmatter name must be 'rwc-contributor', got {meta.get('name')!r}")
    if len(meta.get("description", "")) < 30:
        errs.append(f"{rel_skill}: frontmatter description is missing or too short")
    return errs


def _check_agent_tasks(repo_root: Path) -> tuple[dict[str, Any], list[str]]:
    tasks_path = repo_root / "AGENT_TASKS.json"
    if not tasks_path.is_file():
        return {"task_count": 0, "inputs_checked": 0}, ["Missing AGENT_TASKS.json"]

    try:
        doc = json.loads(tasks_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return {"task_count": 0, "inputs_checked": 0}, [f"Invalid AGENT_TASKS.json: {exc}"]

    errs: list[str] = []
    if not isinstance(doc, dict):
        return {"task_count": 0, "inputs_checked": 0}, ["AGENT_TASKS.json top-level must be an object"]
    if doc.get("schema") != EXPECTED_TASKS_SCHEMA:
        errs.append(
            f"AGENT_TASKS.json schema must be {EXPECTED_TASKS_SCHEMA!r}, got {doc.get('schema')!r}"
        )

    tasks = doc.get("tasks")
    if not isinstance(tasks, list) or not (1 <= len(tasks) <= 20):
        errs.append(
            f"AGENT_TASKS.json tasks must be a list of 1-20 tasks, got {len(tasks) if isinstance(tasks, list) else type(tasks).__name__}"
        )
        return {"task_count": 0, "inputs_checked": 0}, errs

    seen_ids: set[str] = set()
    inputs_checked = 0
    cmd_paths_checked = 0

    for idx, task in enumerate(tasks):
        prefix = f"AGENT_TASKS.json tasks[{idx}]"
        if not isinstance(task, dict):
            errs.append(f"{prefix}: must be an object")
            continue

        tid = task.get("id")
        if not isinstance(tid, str) or not TASK_ID_RE.match(tid):
            errs.append(f"{prefix}: invalid id {tid!r} (expected rwc-task-NN)")
        elif tid in seen_ids:
            errs.append(f"{prefix}: duplicate task id {tid!r}")
        else:
            seen_ids.add(tid)

        if not isinstance(task.get("title"), str) or not task["title"].strip():
            errs.append(f"{prefix} ({tid}): missing non-empty title")
        if task.get("domain") not in ALLOWED_DOMAINS:
            errs.append(f"{prefix} ({tid}): invalid domain {task.get('domain')!r}")
        if task.get("difficulty") not in ALLOWED_DIFFICULTIES:
            errs.append(f"{prefix} ({tid}): invalid difficulty {task.get('difficulty')!r}")
        if not isinstance(task.get("requires_physical_hardware"), bool):
            errs.append(f"{prefix} ({tid}): requires_physical_hardware must be bool")
        if task.get("status") not in ALLOWED_STATUSES:
            errs.append(f"{prefix} ({tid}): invalid status {task.get('status')!r}")

        inputs = task.get("inputs")
        if not isinstance(inputs, list) or not inputs:
            errs.append(f"{prefix} ({tid}): inputs must be a non-empty list")
        else:
            for inp in inputs:
                if not isinstance(inp, str) or not inp.strip() or inp.startswith("/"):
                    errs.append(f"{prefix} ({tid}): invalid repo-relative input path {inp!r}")
                    continue
                inputs_checked += 1
                if not (repo_root / inp).exists():
                    errs.append(f"{prefix} ({tid}): missing input path {inp!r}")

        for list_field in ("deliverables", "verification_commands", "acceptance_criteria", "guardrails"):
            val = task.get(list_field)
            if (
                not isinstance(val, list)
                or not val
                or not all(isinstance(x, str) and x.strip() for x in val)
            ):
                errs.append(f"{prefix} ({tid}): {list_field} must be a non-empty list of strings")

        # Validate concrete repo-relative path tokens inside verification_commands
        for cmd in task.get("verification_commands") or []:
            if not isinstance(cmd, str):
                continue
            for tok in cmd.split():
                repo_rel = _extract_repo_path_from_token(tok)
                if repo_rel is None:
                    continue
                cmd_paths_checked += 1
                if not (repo_root / repo_rel).exists():
                    errs.append(
                        f"{prefix} ({tid}): missing path {repo_rel!r} referenced in verification_command {cmd!r}"
                    )

    stats = {
        "task_count": len(tasks),
        "offline_tasks": sum(1 for t in tasks if isinstance(t, dict) and t.get("requires_physical_hardware") is False),
        "physical_hw_tasks": sum(1 for t in tasks if isinstance(t, dict) and t.get("requires_physical_hardware") is True),
        "inputs_checked": inputs_checked,
        "cmd_paths_checked": cmd_paths_checked,
    }
    return stats, errs


def _check_module_template(repo_root: Path) -> tuple[dict[str, Any], list[str]]:
    verifier = repo_root / "hardware/modules/_template/verify_module.py"
    template_dir = repo_root / "hardware/modules/_template"
    if not verifier.is_file():
        return {}, ["Missing hardware/modules/_template/verify_module.py"]

    errs: list[str] = []

    # 1. Positive test: --template must pass and emit valid JSON + 96 B EEPROM record
    proc_ok = subprocess.run(
        [sys.executable, "-B", str(verifier), "--template", "--json"],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        check=False,
    )
    meta: dict[str, Any] = {"template_check_rc": proc_ok.returncode}
    if proc_ok.returncode != 0:
        errs.append(
            f"verify_module.py --template failed (rc={proc_ok.returncode}): {proc_ok.stderr.strip()}"
        )
        return meta, errs

    try:
        payload = json.loads(proc_ok.stdout)
    except json.JSONDecodeError as exc:
        errs.append(f"verify_module.py --template --json emitted invalid JSON: {exc}")
        return meta, errs

    meta["manifest_digest_hex"] = payload.get("manifest_digest_hex", "")
    meta["eeprom_record_bytes"] = payload.get("eeprom_record_bytes", 0)
    if payload.get("ok") is not True or payload.get("eeprom_record_bytes") != 96:
        errs.append(f"verify_module.py --template unexpected result: {payload}")

    # 2. Negative test: running on _template/ WITHOUT --template must fail (template_only guard)
    proc_guard = subprocess.run(
        [sys.executable, "-B", str(verifier), str(template_dir)],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        check=False,
    )
    meta["template_guard_reject_rc"] = proc_guard.returncode
    if proc_guard.returncode == 0:
        errs.append(
            "verify_module.py failed to reject template_only=true when invoked without --template"
        )

    # 3. Live wire-compatibility cross-check with software/humanoid-a/rwc_h1a/ident.py::parse_record
    rec_hex = payload.get("eeprom_record_hex", "")
    sw_root = repo_root / "software/humanoid-a"
    if rec_hex and (sw_root / "rwc_h1a/ident.py").is_file():
        sys.path.insert(0, str(sw_root))
        try:
            from rwc_h1a import ident  # type: ignore[import-not-found]

            parsed = ident.parse_record(bytes.fromhex(rec_hex))
            if parsed.get("manifest_digest") != payload.get("manifest_digest_hex"):
                errs.append("ident.parse_record() manifest_digest mismatch with verify_module.py")
            if parsed.get("layout") != ident.LAYOUT_V2:
                errs.append(f"ident.parse_record() layout {parsed.get('layout')} != LAYOUT_V2")
            meta["ident_py_crosscheck"] = "PASS"
        except Exception as exc:  # noqa: BLE001
            errs.append(f"ident.py::parse_record() cross-check failed: {exc}")
            meta["ident_py_crosscheck"] = "FAIL"
        finally:
            if str(sw_root) in sys.path:
                sys.path.remove(str(sw_root))

    return meta, errs


def _parse_u16_id(val: Any) -> int | None:
    if isinstance(val, bool):
        return None
    if isinstance(val, int):
        return val if 0 <= val <= 0xFFFF else None
    if isinstance(val, str):
        try:
            parsed = int(val.strip(), 0)
        except ValueError:
            return None
        return parsed if 0 <= parsed <= 0xFFFF else None
    return None


def _check_module_catalog_uniqueness(repo_root: Path) -> tuple[dict[str, Any], list[str]]:
    """Verify unique (vendor_id, product_id) and unique model across all hardware/modules/*/module.json."""
    modules_root = repo_root / "hardware" / "modules"
    if not modules_root.is_dir():
        return {"modules_scanned": 0, "entries": []}, []

    errs: list[str] = []
    entries: list[dict[str, Any]] = []
    seen_vid_pid: dict[tuple[int, int], str] = {}
    seen_models: dict[str, str] = {}

    for mod_json in sorted(modules_root.glob("*/module.json")):
        slug = mod_json.parent.name
        rel = f"hardware/modules/{slug}/module.json"
        try:
            doc = json.loads(mod_json.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            errs.append(f"{rel}: invalid JSON: {exc}")
            continue
        if not isinstance(doc, dict):
            errs.append(f"{rel}: top-level must be a JSON object")
            continue

        template_only = bool(doc.get("template_only", False))
        if slug != "_template" and template_only:
            errs.append(f"{rel}: non-template module must set template_only=false")

        identity = doc.get("identity")
        if not isinstance(identity, dict):
            errs.append(f"{rel}: missing identity object")
            continue

        vid = _parse_u16_id(identity.get("vendor_id"))
        pid = _parse_u16_id(identity.get("product_id"))
        model = identity.get("model")

        if vid is None or pid is None:
            errs.append(
                f"{rel}: invalid vendor_id/product_id ({identity.get('vendor_id')!r}, {identity.get('product_id')!r})"
            )
            continue
        if not isinstance(model, str) or not model.strip():
            errs.append(f"{rel}: missing non-empty identity.model")
            continue

        key = (vid, pid)
        if key in seen_vid_pid:
            errs.append(
                f"{rel}: duplicate (vendor_id=0x{vid:04X}, product_id=0x{pid:04X}) collides with {seen_vid_pid[key]}"
            )
        else:
            seen_vid_pid[key] = slug

        if model in seen_models:
            errs.append(f"{rel}: duplicate identity.model {model!r} collides with {seen_models[model]}")
        else:
            seen_models[model] = slug

        entries.append(
            {
                "slug": slug,
                "vendor_id": f"0x{vid:04X}",
                "product_id": f"0x{pid:04X}",
                "model": model,
                "template_only": template_only,
            }
        )

    return {"modules_scanned": len(entries), "entries": entries}, errs


def _check_antigravity_plugin(repo_root: Path) -> tuple[dict[str, Any], list[str]]:
    """Validate plugins/antigravity/{plugin.json,mcp_config.json,README.md} distribution bundle."""
    plugin_dir = repo_root / "plugins" / "antigravity"
    if not plugin_dir.exists():
        return {"present": False}, ["Missing plugins/antigravity/ distribution bundle"]

    errs: list[str] = []
    meta: dict[str, Any] = {"present": True}

    plugin_json_path = plugin_dir / "plugin.json"
    mcp_json_path = plugin_dir / "mcp_config.json"
    readme_path = plugin_dir / "README.md"

    if not readme_path.is_file():
        errs.append("Missing plugins/antigravity/README.md")

    if not plugin_json_path.is_file():
        errs.append("Missing plugins/antigravity/plugin.json")
    else:
        try:
            pdoc = json.loads(plugin_json_path.read_text(encoding="utf-8"))
            if not isinstance(pdoc, dict):
                errs.append("plugins/antigravity/plugin.json: top-level must be an object")
            else:
                if pdoc.get("name") != "realworldclaw":
                    errs.append(f"plugins/antigravity/plugin.json: name must be 'realworldclaw', got {pdoc.get('name')!r}")
                if not isinstance(pdoc.get("version"), str) or not pdoc["version"].strip():
                    errs.append("plugins/antigravity/plugin.json: missing non-empty version")
                if not isinstance(pdoc.get("description"), str) or len(pdoc["description"].strip()) < 20:
                    errs.append("plugins/antigravity/plugin.json: missing descriptive description")
                prompts = pdoc.get("suggestedPrompts")
                if not isinstance(prompts, list) or len(prompts) < 2 or not all(isinstance(x, str) and x.strip() for x in prompts):
                    errs.append("plugins/antigravity/plugin.json: suggestedPrompts must be a list of >= 2 non-empty strings")
                meta["name"] = pdoc.get("name")
                meta["version"] = pdoc.get("version")
                meta["suggested_prompts"] = len(prompts) if isinstance(prompts, list) else 0
        except (OSError, json.JSONDecodeError) as exc:
            errs.append(f"plugins/antigravity/plugin.json: invalid JSON: {exc}")

    if not mcp_json_path.is_file():
        errs.append("Missing plugins/antigravity/mcp_config.json")
    else:
        try:
            mdoc = json.loads(mcp_json_path.read_text(encoding="utf-8"))
            servers = mdoc.get("mcpServers") if isinstance(mdoc, dict) else None
            if not isinstance(servers, dict) or not servers:
                errs.append("plugins/antigravity/mcp_config.json: mcpServers must be a non-empty object")
            else:
                meta["mcp_servers"] = sorted(servers.keys())
                for sname, cfg in servers.items():
                    if not isinstance(cfg, dict):
                        errs.append(f"plugins/antigravity/mcp_config.json: server {sname!r} must be an object")
                        continue
                    cmd = cfg.get("command")
                    args = cfg.get("args", [])
                    if not isinstance(cmd, str) or not cmd.strip():
                        errs.append(f"plugins/antigravity/mcp_config.json: server {sname!r} missing command")
                    elif cmd.startswith("/"):
                        errs.append(f"plugins/antigravity/mcp_config.json: server {sname!r} command must not be an absolute machine path")
                    if not isinstance(args, list) or not all(isinstance(a, str) for a in args):
                        errs.append(f"plugins/antigravity/mcp_config.json: server {sname!r} args must be a list of strings")
                    else:
                        if "hardware-armed" in args:
                            errs.append(f"plugins/antigravity/mcp_config.json: server {sname!r} must never default to hardware-armed")
                        if "--allow-paid-api" in args:
                            errs.append(f"plugins/antigravity/mcp_config.json: server {sname!r} must never default to --allow-paid-api")
                        if "--mcp" not in args:
                            errs.append(f"plugins/antigravity/mcp_config.json: server {sname!r} must pass --mcp")
        except (OSError, json.JSONDecodeError) as exc:
            errs.append(f"plugins/antigravity/mcp_config.json: invalid JSON: {exc}")

    return meta, errs


def run_all_checks(repo_root: Path) -> dict[str, Any]:
    errors: list[str] = []

    task_stats, task_errs = _check_agent_tasks(repo_root)
    errors.extend(task_errs)

    md_files = [
        "AGENTS.md",
        "CLAUDE.md",
        "CODEX.md",
        "DECISIONS.md",
        "docs/governance/RWC-GOVERNANCE.md",
        "skills/rwc-contributor/SKILL.md",
        "hardware/modules/_template/README.md",
        "plugins/antigravity/README.md",
    ]
    md_paths_checked = 0
    for rel_md in md_files:
        cnt, md_errs = _check_markdown_paths(repo_root, rel_md)
        md_paths_checked += cnt
        errors.extend(md_errs)

    errors.extend(_check_skill_frontmatter(repo_root, "skills/rwc-contributor/SKILL.md"))

    hygiene_files = [
        "AGENTS.md",
        "AGENT_TASKS.json",
        "CLAUDE.md",
        "CODEX.md",
        "DECISIONS.md",
        "docs/governance/RWC-GOVERNANCE.md",
        "skills/rwc-contributor/SKILL.md",
        "hardware/modules/_template/README.md",
        "hardware/modules/_template/module.json",
        "hardware/modules/_template/verify_module.py",
        "plugins/antigravity/plugin.json",
        "plugins/antigravity/mcp_config.json",
        "plugins/antigravity/README.md",
        "scripts/verify_agent_layer.py",
    ]
    hygiene_errs = _check_hygiene(repo_root, hygiene_files)
    errors.extend(hygiene_errs)

    template_meta, template_errs = _check_module_template(repo_root)
    errors.extend(template_errs)

    catalog_meta, catalog_errs = _check_module_catalog_uniqueness(repo_root)
    errors.extend(catalog_errs)

    plugin_meta, plugin_errs = _check_antigravity_plugin(repo_root)
    errors.extend(plugin_errs)

    return {
        "ok": len(errors) == 0,
        "agent_tasks": task_stats,
        "markdown_paths_checked": md_paths_checked,
        "hygiene_files_scanned": len(hygiene_files),
        "hygiene_hits": len(hygiene_errs),
        "module_template": template_meta,
        "module_catalog": catalog_meta,
        "antigravity_plugin": plugin_meta,
        "errors": errors,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Verify the RealWorldClaw Agent-Native contributor layer."
    )
    parser.add_argument(
        "--repo-root",
        type=Path,
        default=Path(__file__).resolve().parent.parent,
        help="Repository root directory",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit deterministic JSON report",
    )
    args = parser.parse_args(argv)

    report = run_all_checks(args.repo_root.resolve())
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        status = "PASS" if report["ok"] else "FAIL"
        t = report["agent_tasks"]
        mt = report["module_template"]
        print(f"verify_agent_layer [{status}]")
        print(
            f"  AGENT_TASKS.json : {t.get('task_count', 0)} tasks "
            f"(offline={t.get('offline_tasks', 0)}, physical_hw={t.get('physical_hw_tasks', 0)}), "
            f"inputs_checked={t.get('inputs_checked', 0)}, cmd_paths_checked={t.get('cmd_paths_checked', 0)}"
        )
        print(
            f"  Markdown links   : {report['markdown_paths_checked']} verified, "
            f"hygiene={report['hygiene_hits']}/{report['hygiene_files_scanned']} files"
        )
        print(
            f"  Module template  : rc={mt.get('template_check_rc')} "
            f"guard_reject_rc={mt.get('template_guard_reject_rc')} "
            f"digest={mt.get('manifest_digest_hex')} "
            f"ident_py={mt.get('ident_py_crosscheck', 'SKIP')}"
        )
        mc = report.get("module_catalog", {})
        pg = report.get("antigravity_plugin", {})
        print(
            f"  Module catalog   : {mc.get('modules_scanned', 0)} unique (vendor_id, product_id) & model entries"
        )
        print(
            f"  Antigravity pkg  : name={pg.get('name')} v={pg.get('version')} "
            f"servers={','.join(pg.get('mcp_servers', []))} prompts={pg.get('suggested_prompts', 0)}"
        )
        for err in report["errors"]:
            print(f"  ERROR: {err}", file=sys.stderr)

    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
