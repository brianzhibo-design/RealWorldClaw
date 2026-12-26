#!/usr/bin/env python3
"""Pure-stdlib unit and live integration tests for scripts/agent_pr_gate.py."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

sys.dont_write_bytecode = True

REPO_ROOT = Path(__file__).resolve().parents[1]
GATE_SCRIPT = REPO_ROOT / "scripts" / "agent_pr_gate.py"


def _run_gate(
    args: list[str],
    *,
    repo_root: Path | None = None,
) -> subprocess.CompletedProcess[str]:
    cmd = [sys.executable, "-B", str(GATE_SCRIPT), *args]
    if repo_root is not None:
        cmd.extend(["--repo-root", str(repo_root)])
    return subprocess.run(cmd, cwd=str(REPO_ROOT), capture_output=True, text=True, check=False)


def _run_gate_json(args: list[str], *, repo_root: Path | None = None) -> tuple[int, dict[str, Any], str]:
    proc = _run_gate([*args, "--json"], repo_root=repo_root)
    payload = json.loads(proc.stdout)
    return proc.returncode, payload, proc.stdout


def _guard_map(payload: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {g["id"]: g for g in payload["guards"]}


def _check_ids(payload: dict[str, Any]) -> list[str]:
    return [c["id"] for c in payload["planned_checks"]]


class TestAgentPrGateRouting(unittest.TestCase):
    def test_electronics_routing_on_main(self) -> None:
        rc, data, _ = _run_gate_json(["--files", "hardware/humanoid-a/electronics/README.md", "--dry-run"])
        self.assertEqual(rc, 0)
        self.assertEqual(data["schema"], "rwc.agent_pr_gate.v1")
        self.assertEqual(data["mode"], "dry_run")
        ids = _check_ids(data)
        self.assertIn("electronics_verify_all", ids)
        self.assertIn("electronics_verify_pcb_templates", ids)
        self.assertIn("electronics_check_dfm_bom", ids)

    def test_description_routing(self) -> None:
        rc, data, _ = _run_gate_json(["--files", "hardware/humanoid-a/description/README.md", "--dry-run"])
        self.assertEqual(rc, 0)
        self.assertEqual(
            _check_ids(data),
            [
                "description_generate_check",
                "description_verify",
                "description_verify_conventions",
            ],
        )

    def test_cad_packages_routing(self) -> None:
        rc, data, _ = _run_gate_json(
            [
                "--files",
                "hardware/humanoid-a/bench-stage0/README.md",
                "hardware/humanoid-a/bumper-ring/verify_bumper.py",
                "hardware/humanoid-a/calib-jig/README.md",
                "--dry-run",
            ]
        )
        self.assertEqual(rc, 0)
        ids = _check_ids(data)
        self.assertIn("bench_stage0_verify", ids)
        self.assertIn("bumper_ring_verify", ids)
        self.assertIn("calib_jig_verify", ids)

    def test_calc_routing(self) -> None:
        rc, data, _ = _run_gate_json(["--files", "hardware/humanoid-a/calc/status_conflicts.py", "--dry-run"])
        self.assertEqual(rc, 0)
        ids = _check_ids(data)
        self.assertIn("calc_verify_conventions", ids)
        self.assertIn("calc_arm_tradeoff", ids)
        self.assertIn("calc_status_conflicts", ids)

    def test_modules_template_and_custom_module_routing(self) -> None:
        rc, data, _ = _run_gate_json(
            [
                "--files",
                "hardware/modules/_template/module.json",
                "hardware/modules/lidar-ring/module.json",
                "--dry-run",
            ]
        )
        self.assertEqual(rc, 0)
        cmds = {c["id"]: c["command"] for c in data["planned_checks"]}
        self.assertEqual(
            cmds["module_verify_template"],
            ["python3", "-B", "hardware/modules/_template/verify_module.py", "--template"],
        )
        self.assertEqual(
            cmds["module_verify_lidar_ring"],
            ["python3", "-B", "hardware/modules/_template/verify_module.py", "hardware/modules/lidar-ring"],
        )

    def test_agent_layer_routing(self) -> None:
        for path in (
            "AGENTS.md",
            "AGENT_TASKS.json",
            "CLAUDE.md",
            "CODEX.md",
            "DECISIONS.md",
            "docs/governance/RWC-GOVERNANCE.md",
            "skills/rwc-contributor/SKILL.md",
            "scripts/verify_agent_layer.py",
            "plugins/antigravity/plugin.json",
            "plugins/antigravity/mcp_config.json",
        ):
            rc, data, _ = _run_gate_json(["--files", path, "--dry-run"])
            self.assertEqual(rc, 0, msg=path)
            self.assertIn("agent_layer_verify", _check_ids(data), msg=path)

    def test_module_local_verify_auto_discovery_and_catalog_check(self) -> None:
        # Live reference module env-sense-1u auto-discovers verify_env_sense.py + template verifier + agent_layer_verify
        rc, data, _ = _run_gate_json(
            ["--files", "hardware/modules/env-sense-1u/module.json", "--dry-run"]
        )
        self.assertEqual(rc, 0)
        cmds = {c["id"]: c["command"] for c in data["planned_checks"]}
        self.assertEqual(
            cmds["module_verify_env_sense_1u"],
            ["python3", "-B", "hardware/modules/_template/verify_module.py", "hardware/modules/env-sense-1u"],
        )
        self.assertEqual(
            cmds["module_local_env_sense_1u_verify_env_sense"],
            ["python3", "-B", "hardware/modules/env-sense-1u/verify_env_sense.py"],
        )
        self.assertIn("agent_layer_verify", cmds)

        # Synthetic module with verify_*.py auto-discovers without hardcoding in agent_pr_gate.py
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            mod_dir = root / "hardware" / "modules" / "tof-prox-1u"
            tmpl_dir = root / "hardware" / "modules" / "_template"
            mod_dir.mkdir(parents=True)
            tmpl_dir.mkdir(parents=True)
            (tmpl_dir / "verify_module.py").write_text("print('[PASS] ok')\n", encoding="utf-8")
            (mod_dir / "module.json").write_text("{}\n", encoding="utf-8")
            (mod_dir / "verify_tof_prox.py").write_text("print('[PASS] tof')\n", encoding="utf-8")
            rc_syn, syn, _ = _run_gate_json(
                ["--files", "hardware/modules/tof-prox-1u/module.json", "--dry-run"],
                repo_root=root,
            )
            self.assertEqual(rc_syn, 0)
            syn_cmds = {c["id"]: c["command"] for c in syn["planned_checks"]}
            self.assertEqual(
                syn_cmds["module_local_tof_prox_1u_verify_tof_prox"],
                ["python3", "-B", "hardware/modules/tof-prox-1u/verify_tof_prox.py"],
            )

    def test_python_ruff_auto_planned_for_existing_py_files(self) -> None:
        rc, data, _ = _run_gate_json(["--files", "scripts/agent_pr_gate.py", "--dry-run"])
        self.assertEqual(rc, 0)
        cmds = {c["id"]: c["command"] for c in data["planned_checks"]}
        skipped_ids = {s["id"] for s in data["skipped_missing_verifiers"]}
        if "python_ruff" in cmds:
            self.assertEqual(cmds["python_ruff"], ["ruff", "check", "--no-cache", "scripts/agent_pr_gate.py"])
        else:
            self.assertIn("python_ruff", skipped_ids)

    def test_rust_pilot_fast_vs_full_routing(self) -> None:
        rc1, fast, _ = _run_gate_json(["--files", "software/rust-pilot/README.md", "--dry-run"])
        self.assertEqual(rc1, 0)
        self.assertEqual(_check_ids(fast), ["rust_pilot_unwrap_budget", "rust_pilot_cargo_fmt"])

        rc2, full, _ = _run_gate_json(["--files", "software/rust-pilot/README.md", "--dry-run", "--full"])
        self.assertEqual(rc2, 0)
        self.assertEqual(
            _check_ids(full),
            [
                "rust_pilot_unwrap_budget",
                "rust_pilot_cargo_fmt",
                "rust_pilot_cargo_clippy",
                "rust_pilot_cargo_test",
            ],
        )

    def test_frontend_dry_run_plans_without_executing(self) -> None:
        rc, data, _ = _run_gate_json(["--files", "frontend/app/page.tsx", "--dry-run"])
        self.assertEqual(rc, 0)
        self.assertEqual(_check_ids(data), ["frontend_lint", "frontend_typecheck", "frontend_test"])
        self.assertTrue(all(c["cwd"] == "frontend" and c["executed"] is False for c in data["planned_checks"]))

    def test_taste_module_signal_and_probe_board_routing(self) -> None:
        rc, data, _ = _run_gate_json(
            [
                "--files",
                "hardware/taste-module/signal/test_flavor_signal.py",
                "hardware/taste-module/probe-board/README.md",
                "--dry-run",
            ]
        )
        self.assertEqual(rc, 0)
        ids = _check_ids(data)
        self.assertIn("taste_module_signal_tests", ids)
        self.assertIn("taste_module_probe_board_sch", ids)

    def test_organ_compiler_and_organ_loop_routing(self) -> None:
        rc, data, _ = _run_gate_json(
            [
                "--files",
                "hardware/organ-compiler/README.md",
                "software/organ-loop/README.md",
                "--dry-run",
            ]
        )
        self.assertEqual(rc, 0)
        ids = _check_ids(data)
        self.assertIn("organ_compiler_verify", ids)
        self.assertIn("organ_loop_tests", ids)
        self.assertIn("organ_loop_synth_demo", ids)
        skipped_ids = {s["id"] for s in data["skipped_missing_verifiers"]}
        for ruff_id in ("organ_compiler_ruff", "organ_loop_ruff"):
            self.assertTrue(ruff_id in ids or ruff_id in skipped_ids, msg=ruff_id)

    def test_render_studio_routing(self) -> None:
        for cmf_path in (
            "docs/design/RWC-ID-CMF-001.md",
            "hardware/render-studio/cmf_tokens.json",
        ):
            rc, data, _ = _run_gate_json(["--files", cmf_path, "--dry-run"])
            self.assertEqual(rc, 0, msg=cmf_path)
            ids = _check_ids(data)
            skipped_ids = {s["id"] for s in data["skipped_missing_verifiers"]}
            self.assertIn("render_studio_verify", ids, msg=cmf_path)
            self.assertTrue(
                "render_studio_ruff" in ids or "render_studio_ruff" in skipped_ids,
                msg=cmf_path,
            )

    def test_future_verifiers_auto_activate_when_present(self) -> None:
        future_scripts = [
            "hardware/humanoid-a/electronics/pcb_placement_check.py",
            "hardware/humanoid-a/bench-stage0/analyze_drop_test.py",
            "hardware/humanoid-a/calc/power_budget.py",
            "hardware/taste-module/verify_taste_cad.py",
            "software/bridges/tests/test_bridges.py",
            "software/sim-envs/rwc_h1a_env/test_env.py",
        ]
        probe_files = [
            "hardware/humanoid-a/electronics/README.md",
            "hardware/humanoid-a/bench-stage0/README.md",
            "hardware/humanoid-a/calc/arm_tradeoff.py",
            "hardware/taste-module/README.md",
            "software/bridges/README.md",
            "software/sim-envs/rwc_h1a_env/descriptor.py",
        ]
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            # Before scripts exist: all 6 are cleanly deferred in skipped_missing_verifiers
            rc0, d0, _ = _run_gate_json(["--files", *probe_files, "--dry-run"], repo_root=root)
            self.assertEqual(rc0, 0)
            skipped = {s["script"] for s in d0["skipped_missing_verifiers"]}
            for rel in future_scripts:
                self.assertIn(rel, skipped)

            # Once scripts appear on disk: all 6 auto-activate immediately!
            for rel in future_scripts:
                p = root / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text("#!/usr/bin/env python3\nprint('ok')\n", encoding="utf-8")

            rc1, d1, _ = _run_gate_json(["--files", *probe_files, "--dry-run"], repo_root=root)
            self.assertEqual(rc1, 0)
            active_ids = set(_check_ids(d1))
            for expected_id in (
                "electronics_pcb_placement_check",
                "bench_stage0_drop_template_check",
                "calc_power_budget",
                "taste_module_verify_cad",
                "bridges_tests",
                "sim_envs_tests",
            ):
                self.assertIn(expected_id, active_ids)


class TestAgentPrGateGuards(unittest.TestCase):
    def test_manifests_direct_edit_blocked_and_generator_edit_allowed(self) -> None:
        rc_bad, bad, _ = _run_gate_json(["--files", "software/humanoid-a/manifests/arm-h1a.json", "--dry-run"])
        self.assertEqual(rc_bad, 1)
        self.assertFalse(bad["ok"])
        self.assertFalse(_guard_map(bad)["manifests_single_source"]["ok"])

        rc_ok, ok, _ = _run_gate_json(
            [
                "--files",
                "software/humanoid-a/manifests/arm-h1a.json",
                "software/humanoid-a/manifests/build_manifests.py",
                "--dry-run",
            ]
        )
        self.assertEqual(rc_ok, 0)
        self.assertTrue(_guard_map(ok)["manifests_single_source"]["ok"])

    def test_description_urdf_xml_direct_edit_blocked_and_generator_allowed(self) -> None:
        for gen_file in ("hardware/humanoid-a/description/rwc_h1a.urdf", "hardware/humanoid-a/description/rwc_h1a.xml"):
            rc_bad, bad, _ = _run_gate_json(["--files", gen_file, "--dry-run"])
            self.assertEqual(rc_bad, 1)
            self.assertFalse(_guard_map(bad)["description_single_source"]["ok"])

            rc_ok, ok, _ = _run_gate_json(
                [
                    "--files",
                    gen_file,
                    "hardware/humanoid-a/description/generate_description.py",
                    "--dry-run",
                ]
            )
            self.assertEqual(rc_ok, 0)
            self.assertTrue(_guard_map(ok)["description_single_source"]["ok"])

    def test_kicad_sch_direct_edit_guard_and_escape_hatch(self) -> None:
        sch = "hardware/humanoid-a/electronics/arm-board/arm-board.kicad_sch"
        rc_bad, bad, _ = _run_gate_json(["--files", sch, "--dry-run"])
        self.assertEqual(rc_bad, 1)
        self.assertFalse(_guard_map(bad)["kicad_sch_single_source"]["ok"])

        # Allowed when generator script is edited alongside
        rc_gen, gen_ok, _ = _run_gate_json(
            ["--files", sch, "hardware/humanoid-a/electronics/arm-board/tools/build.py", "--dry-run"]
        )
        self.assertEqual(rc_gen, 0)
        self.assertTrue(_guard_map(gen_ok)["kicad_sch_single_source"]["ok"])

        # Explicit escape hatch waives with clear audit trail
        rc_waived, waived, _ = _run_gate_json(["--files", sch, "--allow-hand-edited-sch", "--dry-run"])
        self.assertEqual(rc_waived, 0)
        g = _guard_map(waived)["kicad_sch_single_source"]
        self.assertTrue(g["ok"])
        self.assertEqual(g["status"], "waived")

    def test_junk_artifacts_rejected(self) -> None:
        junk_cases = [
            "hardware/humanoid-a/electronics/arm-board/arm-board.kicad_prl",
            "scripts/__pycache__/agent_pr_gate.cpython-312.pyc",
            "software/rust-pilot/target/debug/rwc-pilot",
            "hardware/.DS_Store",
            "frontend/.next/trace",
        ]
        for junk in junk_cases:
            rc, data, _ = _run_gate_json(["--files", junk, "--dry-run"])
            self.assertEqual(rc, 1, msg=junk)
            self.assertFalse(_guard_map(data)["junk_artifacts"]["ok"], msg=junk)

    def test_hygiene_redlines_detect_local_paths_trailers_and_banned_words(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "docs").mkdir()
            # Founder mission statement is explicitly permitted per DECISIONS.md
            mission_path = root / "docs" / "mission.md"
            mission_path.write_text(
                "Mission: Give every AI a body / 让每个 AI 拥有身体\n",
                encoding="utf-8",
            )
            rc_mission, mission, _ = _run_gate_json(
                ["--files", "docs/mission.md", "--dry-run"], repo_root=root
            )
            self.assertEqual(rc_mission, 0)
            self.assertTrue(_guard_map(mission)["hygiene_redlines"]["ok"])

            bad_path = root / "docs" / "note.md"
            bad_path.write_text(
                "local=" + "/Users" + "/alice/proj\n"
                + "Co-Authored-" + "By: Bot <bot@example.com>\n"
                + "bad_word: " + "底" + "座\n",
                encoding="utf-8",
            )
            rc_bad, bad, _ = _run_gate_json(["--files", "docs/note.md", "--dry-run"], repo_root=root)
            self.assertEqual(rc_bad, 1)
            violations = _guard_map(bad)["hygiene_redlines"]["violations"]
            self.assertEqual(len(violations), 3)

            # Fixture path is cleanly excluded
            (root / "tests" / "fixtures").mkdir(parents=True)
            fix_path = root / "tests" / "fixtures" / "sample.md"
            fix_path.write_text("fixture=" + "/Users" + "/test\n", encoding="utf-8")
            rc_fix, fix, _ = _run_gate_json(["--files", "tests/fixtures/sample.md", "--dry-run"], repo_root=root)
            self.assertEqual(rc_fix, 0)
            self.assertTrue(_guard_map(fix)["hygiene_redlines"]["ok"])

    def test_readonly_archive_skips_legacy_wording_and_ruff_but_blocks_local_paths(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "docs" / "archive" / "legacy").mkdir(parents=True)
            (root / "hardware" / "_archive" / "old").mkdir(parents=True)
            (root / "archive" / "legacy-platform").mkdir(parents=True)
            arch_md = root / "docs" / "archive" / "legacy" / "old.md"
            arch_md.write_text("legacy word: " + "底" + "座\n", encoding="utf-8")
            arch_py = root / "hardware" / "_archive" / "old" / "old_script.py"
            arch_py.write_text("import os, sys\n", encoding="utf-8")
            arch_plat_py = root / "archive" / "legacy-platform" / "old_api.py"
            arch_plat_py.write_text("import os, sys\n", encoding="utf-8")

            rc_ok, ok, _ = _run_gate_json(
                [
                    "--files",
                    "docs/archive/legacy/old.md",
                    "hardware/_archive/old/old_script.py",
                    "archive/legacy-platform/old_api.py",
                    "--dry-run",
                ],
                repo_root=root,
            )
            self.assertEqual(rc_ok, 0)
            self.assertTrue(_guard_map(ok)["hygiene_redlines"]["ok"])
            self.assertNotIn("python_ruff", _check_ids(ok))

            # Local path leaks inside archives remain strictly blocked
            arch_md.write_text("leak=" + "/Users" + "/alice/proj\n", encoding="utf-8")
            rc_bad, bad, _ = _run_gate_json(
                ["--files", "docs/archive/legacy/old.md", "--dry-run"],
                repo_root=root,
            )
            self.assertEqual(rc_bad, 1)
            self.assertFalse(_guard_map(bad)["hygiene_redlines"]["ok"])


class TestAgentPrGateLiveAndGit(unittest.TestCase):
    def test_live_run_agents_md_passes_and_json_is_deterministic(self) -> None:
        rc1, data1, raw1 = _run_gate_json(["--files", "AGENTS.md", "--run"])
        rc2, data2, raw2 = _run_gate_json(["--files", "AGENTS.md", "--run"])
        self.assertEqual(rc1, 0)
        self.assertEqual(rc2, 0)
        self.assertTrue(data1["ok"])
        self.assertEqual(data1["summary"]["executed_check_count"], 1)
        self.assertEqual(data1["summary"]["failed_check_count"], 0)
        self.assertEqual(data1["planned_checks"][0]["id"], "agent_layer_verify")
        self.assertEqual(data1["planned_checks"][0]["exit_code"], 0)
        self.assertEqual(raw1, raw2, "Live --run --json output must be byte-for-byte deterministic")
        self.assertEqual(data1, data2)

    def test_live_run_markdown_checklist_output(self) -> None:
        proc = _run_gate(["--files", "AGENTS.md", "--run", "--markdown"])
        self.assertEqual(proc.returncode, 0)
        self.assertIn("## Agent Hardware PR Gate — **PASS**", proc.stdout)
        self.assertIn("- [x] `python3 -B scripts/verify_agent_layer.py` — **PASS**", proc.stdout)

    def test_summary_line_prefers_primary_verdict_over_trailing_warn(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "scripts").mkdir()
            (root / "AGENTS.md").write_text("# Clean\n", encoding="utf-8")
            (root / "scripts" / "verify_agent_layer.py").write_text(
                "print('[PASS] RWC-MOD-TEST: 96 B EEPROM verified')\n"
                "print('  WARN: vendor_id 0xFFF0 is in the DIY/experimental range')\n",
                encoding="utf-8",
            )
            rc, data, _ = _run_gate_json(["--files", "AGENTS.md", "--run"], repo_root=root)
            self.assertEqual(rc, 0)
            self.assertEqual(
                data["planned_checks"][0]["summary_line"],
                "[PASS] RWC-MOD-TEST: 96 B EEPROM verified",
            )

            # Failing verifier with trailing WARN still surfaces [FAIL] line
            (root / "scripts" / "verify_agent_layer.py").write_text(
                "import sys\n"
                "print('[FAIL] CRC mismatch on EEPROM record')\n"
                "print('  WARN: vendor_id 0xFFF0 is experimental')\n"
                "sys.exit(2)\n",
                encoding="utf-8",
            )
            rc_fail, fail_data, _ = _run_gate_json(["--files", "AGENTS.md", "--run"], repo_root=root)
            self.assertEqual(rc_fail, 1)
            self.assertEqual(
                fail_data["planned_checks"][0]["summary_line"],
                "[FAIL] CRC mismatch on EEPROM record",
            )

    def test_verify_agent_layer_catches_duplicate_module_ids(self) -> None:
        sys.path.insert(0, str(REPO_ROOT / "scripts"))
        try:
            import verify_agent_layer  # type: ignore[import-not-found]

            with tempfile.TemporaryDirectory() as td:
                root = Path(td)
                for slug, pid, model in (
                    ("mod-a", 257, "RWC-MOD-A"),
                    ("mod-b", 257, "RWC-MOD-B"),
                ):
                    d = root / "hardware" / "modules" / slug
                    d.mkdir(parents=True)
                    (d / "module.json").write_text(
                        json.dumps(
                            {
                                "template_only": False,
                                "identity": {"vendor_id": 65520, "product_id": pid, "model": model},
                            }
                        ),
                        encoding="utf-8",
                    )
                meta, errs = verify_agent_layer._check_module_catalog_uniqueness(root)
                self.assertEqual(meta["modules_scanned"], 2)
                self.assertTrue(any("duplicate (vendor_id=0xFFF0, product_id=0x0101)" in e for e in errs), errs)
        finally:
            if str(REPO_ROOT / "scripts") in sys.path:
                sys.path.remove(str(REPO_ROOT / "scripts"))

    def test_live_run_propagates_failing_verifier(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "scripts").mkdir()
            (root / "AGENTS.md").write_text("# Clean\n", encoding="utf-8")
            (root / "scripts" / "verify_agent_layer.py").write_text(
                "import sys\nprint('synthetic failure')\nsys.exit(3)\n",
                encoding="utf-8",
            )
            rc, data, _ = _run_gate_json(["--files", "AGENTS.md", "--run"], repo_root=root)
            self.assertEqual(rc, 1)
            self.assertFalse(data["ok"])
            self.assertEqual(data["summary"]["failed_check_count"], 1)
            self.assertEqual(data["planned_checks"][0]["exit_code"], 3)

    def test_git_discovery_committed_and_untracked(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            subprocess.run(["git", "init", "-q"], cwd=str(root), check=True)
            subprocess.run(["git", "config", "user.email", "ci@example.com"], cwd=str(root), check=True)
            subprocess.run(["git", "config", "user.name", "CI"], cwd=str(root), check=True)
            (root / "README.md").write_text("init\n", encoding="utf-8")
            subprocess.run(["git", "add", "README.md"], cwd=str(root), check=True)
            subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=str(root), check=True)
            base_sha = subprocess.run(
                ["git", "rev-parse", "HEAD"], cwd=str(root), capture_output=True, text=True, check=True
            ).stdout.strip()

            (root / "AGENTS.md").write_text("# Agent guide\n", encoding="utf-8")
            subprocess.run(["git", "add", "AGENTS.md"], cwd=str(root), check=True)
            subprocess.run(["git", "commit", "-q", "-m", "add agents"], cwd=str(root), check=True)

            # Add an untracked file on top
            (root / "hardware" / "humanoid-a" / "bumper-ring").mkdir(parents=True)
            (root / "hardware" / "humanoid-a" / "bumper-ring" / "note.md").write_text("clean\n", encoding="utf-8")

            rc, data, _ = _run_gate_json(["--base", base_sha, "--dry-run"], repo_root=root)
            self.assertEqual(rc, 0)
            self.assertEqual(data["discovery"]["source"], "git")
            self.assertEqual(
                data["discovery"]["touched_files"],
                ["AGENTS.md", "hardware/humanoid-a/bumper-ring/note.md"],
            )

    def test_git_mode_hygiene_scans_only_added_lines_on_modified_files(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            subprocess.run(["git", "init", "-q"], cwd=str(root), check=True)
            subprocess.run(["git", "config", "user.email", "ci@example.com"], cwd=str(root), check=True)
            subprocess.run(["git", "config", "user.name", "CI"], cwd=str(root), check=True)
            doc = root / "legacy.md"
            # Pre-existing legacy line on base commit
            doc.write_text("line1: 机械" + "底" + "座 219 mm\nline2: ok\n", encoding="utf-8")
            subprocess.run(["git", "add", "legacy.md"], cwd=str(root), check=True)
            subprocess.run(["git", "commit", "-q", "-m", "base"], cwd=str(root), check=True)
            base_sha = subprocess.run(
                ["git", "rev-parse", "HEAD"], cwd=str(root), capture_output=True, text=True, check=True
            ).stdout.strip()

            # Clean edit on unrelated line passes git-diff hygiene guard
            doc.write_text("line1: 机械" + "底" + "座 219 mm\nline2: updated cleanly\n", encoding="utf-8")
            rc_ok, d_ok, _ = _run_gate_json(["--base", base_sha, "--dry-run"], repo_root=root)
            self.assertEqual(rc_ok, 0)
            self.assertTrue(_guard_map(d_ok)["hygiene_redlines"]["ok"])

            # Adding a new line with a local path fails git-diff hygiene guard
            doc.write_text(
                "line1: 机械" + "底" + "座 219 mm\nline2: updated cleanly\nline3: " + "/Users" + "/dev/x\n",
                encoding="utf-8",
            )
            rc_bad, d_bad, _ = _run_gate_json(["--base", base_sha, "--dry-run"], repo_root=root)
            self.assertEqual(rc_bad, 1)
            self.assertFalse(_guard_map(d_bad)["hygiene_redlines"]["ok"])
            self.assertEqual(len(_guard_map(d_bad)["hygiene_redlines"]["violations"]), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
