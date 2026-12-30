#!/usr/bin/env python3
"""Unit & subprocess CLI tests for Self-Replication Closure Calculator & Unified RWC CLI."""
from __future__ import annotations

import json
import math
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest
from decimal import Decimal
from typing import Any

HERE = pathlib.Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[1]
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from self_rep_bom import (  # noqa: E402
    ALL_MACHINE_IDS,
    COMMERCIAL_CLOSED_PRINTER_USD,
    COMMERCIAL_SPOOL_USD_PER_KG,
    MILL0_FALLBACK_SPEC,
    PET_USABLE_GRAMS_PER_BOTTLE,
    SELF_REP_REPORT_SCHEMA,
    compute_self_replication_report,
    format_self_rep_summary,
    verify_dag_acyclic,
)


def _isolated_cli_env(td: str) -> dict[str, str]:
    return {
        **os.environ,
        "RWC_ROUTER_ENV_PATH": str(pathlib.Path(td) / "router.env"),
        "RWC_FAB_ENV_PATH": str(pathlib.Path(td) / "fab.env"),
        "RWC_ROUTER_PLUGINS_DIR": str(pathlib.Path(td) / "plugins"),
    }


def _run_rwc_cli(args: list[str], *, env: dict[str, str], check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-B", str(HERE / "rwc_cli.py"), *args],
        capture_output=True,
        text=True,
        timeout=20,
        check=check,
        env=env,
    )


class TestSelfReplicationCalculator(unittest.TestCase):
    def test_real_on_disk_spec_loading_and_determinism(self) -> None:
        report_a = compute_self_replication_report(target="all", repo_root=REPO_ROOT)
        report_b = compute_self_replication_report(target="all", repo_root=REPO_ROOT)

        self.assertTrue(report_a["ok"])
        self.assertEqual(report_a["schema"], SELF_REP_REPORT_SCHEMA)
        self.assertEqual(json.dumps(report_a, sort_keys=True), json.dumps(report_b, sort_keys=True))

        # Node-0, Fab-0, and Filament-0 must be loaded from real on-disk JSON specs
        machines = report_a["machines"]
        self.assertEqual(set(machines.keys()), set(ALL_MACHINE_IDS))
        for mid in ("node-0", "fab-0", "filament-0"):
            self.assertEqual(machines[mid]["spec_source"], "on_disk")

        # Verify Node-0 enclosure mass matches hardware/node-0/node0_spec.json directly
        node0_raw = json.loads((REPO_ROOT / "hardware/node-0/node0_spec.json").read_text(encoding="utf-8"))
        self.assertAlmostEqual(
            machines["node-0"]["printable_mass_g"],
            float(node0_raw["enclosure"]["estimated_mass_g"]) * int(node0_raw["enclosure"]["quantity"]),
            places=2,
        )

        # Verify Fab-0 BOM and printable part totals match hardware/fab-0/fab0_spec.json directly
        fab0_raw = json.loads((REPO_ROOT / "hardware/fab-0/fab0_spec.json").read_text(encoding="utf-8"))
        expected_fab0_mass = round(
            sum(float(p["target_mass_g"]) * int(p["quantity_per_printer"]) for p in fab0_raw["printable_self_replication_parts"]),
            2,
        )
        expected_fab0_pieces = sum(int(p["quantity_per_printer"]) for p in fab0_raw["printable_self_replication_parts"])
        self.assertAlmostEqual(machines["fab-0"]["printable_mass_g"], expected_fab0_mass, places=2)
        self.assertEqual(machines["fab-0"]["printable_part_count"], expected_fab0_pieces)
        self.assertAlmostEqual(machines["fab-0"]["commercial_bom_usd"], float(fab0_raw["bom_total_usd"]), places=2)

        # Verify Filament-0 base BOM matches hardware/filament-0/filament0_spec.json
        fil0_raw = json.loads((REPO_ROOT / "hardware/filament-0/filament0_spec.json").read_text(encoding="utf-8"))
        self.assertAlmostEqual(
            machines["filament-0"]["commercial_bom_usd"],
            float(fil0_raw["bom_summary_usd"]["base_pet_pulltruder_usd"]),
            places=2,
        )

        # Mill-0 gracefully loads on-disk if present or uses verified built-in fallback
        mill0_on_disk = (REPO_ROOT / "hardware/mill-0/mill0_spec.json").exists()
        self.assertEqual(machines["mill-0"]["spec_source"], "on_disk" if mill0_on_disk else "builtin_fallback")
        self.assertGreater(machines["mill-0"]["commercial_bom_usd"], 0.0)

        # Ensure zero absolute host paths leak into serialized report
        dumped = json.dumps(report_a)
        self.assertNotIn(str(REPO_ROOT), dumped)

    def test_mill0_graceful_on_disk_loading_when_spec_present(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            fake_root = pathlib.Path(td)
            for rel in (
                "hardware/node-0/node0_spec.json",
                "hardware/fab-0/fab0_spec.json",
                "hardware/filament-0/filament0_spec.json",
            ):
                dst = fake_root / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(REPO_ROOT / rel, dst)

            # Without mill0_spec.json -> builtin_fallback
            fallback_rep = compute_self_replication_report(target="mill-0", repo_root=fake_root)
            self.assertEqual(fallback_rep["machines"]["mill-0"]["spec_source"], "builtin_fallback")

            # With on-disk mill0_spec.json -> on_disk with custom BOM verified
            mill_spec: dict[str, Any] = json.loads(json.dumps(MILL0_FALLBACK_SPEC))
            mill_spec["bom_total_usd"] = 335.5
            mill_path = fake_root / "hardware/mill-0/mill0_spec.json"
            mill_path.parent.mkdir(parents=True, exist_ok=True)
            mill_path.write_text(json.dumps(mill_spec, indent=2), encoding="utf-8")

            disk_rep = compute_self_replication_report(target="mill-0", repo_root=fake_root)
            self.assertEqual(disk_rep["machines"]["mill-0"]["spec_source"], "on_disk")
            self.assertAlmostEqual(disk_rep["machines"]["mill-0"]["commercial_bom_usd"], 335.5, places=2)

    def test_pet_bottle_math_and_honest_closure_bounds(self) -> None:
        report = compute_self_replication_report(target="all", repo_root=REPO_ROOT)
        summary = report["summary"]

        # Aggregate honest bounds: strictly 0 < closure < 100 (NEVER fake 100% self-replication!)
        self.assertGreater(summary["closure_mass_pct"], 0.0)
        self.assertLess(summary["closure_mass_pct"], 100.0)
        self.assertGreater(summary["closure_parts_pct"], 0.0)
        self.assertLess(summary["closure_parts_pct"], 100.0)

        for mid, m in report["machines"].items():
            # Brutally honest closure invariants per machine
            self.assertGreater(m["closure_mass_pct"], 0.0, msg=f"{mid} closure_mass_pct must be > 0")
            self.assertLess(m["closure_mass_pct"], 100.0, msg=f"{mid} closure_mass_pct must never fake 100%")
            self.assertGreater(m["closure_parts_pct"], 0.0, msg=f"{mid} closure_parts_pct must be > 0")
            self.assertLess(m["closure_parts_pct"], 100.0, msg=f"{mid} closure_parts_pct must never fake 100%")

            # Exact 22.0g/bottle math verification
            expected_exact = round(m["printable_mass_g"] / PET_USABLE_GRAMS_PER_BOTTLE, 2)
            expected_ceil = int(math.ceil(m["printable_mass_g"] / PET_USABLE_GRAMS_PER_BOTTLE))
            self.assertAlmostEqual(m["pet_bottles_1_5l_exact"], expected_exact, places=2)
            self.assertEqual(m["pet_bottles_1_5l"], expected_ceil)
            self.assertGreater(m["estimated_print_hours"], 0.0)
            self.assertGreater(m["filament0_pull_hours"], 0.0)

            # Outsourced critical commodities must always be explicitly disclosed & voltage <= 48V
            self.assertGreaterEqual(len(m["outsourced_critical_commodities"]), 4)
            self.assertLessEqual(m["voltage_envelope_v"], 48.0)

        # Aggregate PET bottle math matches summed printable mass
        expected_total_exact = round(summary["total_printable_mass_g"] / PET_USABLE_GRAMS_PER_BOTTLE, 2)
        self.assertAlmostEqual(summary["total_pet_bottles_1_5l_exact"], expected_total_exact, places=2)
        self.assertEqual(
            summary["total_pet_bottles_1_5l"],
            int(math.ceil(summary["total_printable_mass_g"] / PET_USABLE_GRAMS_PER_BOTTLE)),
        )

    def test_dependency_dag_acyclicity_and_cycle_detection(self) -> None:
        report = compute_self_replication_report(target="all", repo_root=REPO_ROOT)
        dag = report["dependency_dag"]
        self.assertTrue(dag["acyclic"])
        self.assertEqual(len(dag["topological_order"]), dag["node_count"])

        # Verify core cross-machine causal flow in topological order
        order = dag["topological_order"]
        self.assertLess(order.index("pet_waste_bottles"), order.index("filament-0"))
        self.assertLess(order.index("filament-0"), order.index("fab-0"))
        self.assertLess(order.index("fab-0"), order.index("fab-0-daughter"))
        self.assertLess(order.index("fab-0"), order.index("mill-0"))
        self.assertLess(order.index("mill-0"), order.index("node-0"))

        # Negative test: confirm verify_dag_acyclic detects an injected cycle
        cyclic = {
            "nodes": [{"id": "a"}, {"id": "b"}],
            "edges": [{"from": "a", "to": "b"}, {"from": "b", "to": "a"}],
        }
        check = verify_dag_acyclic(cyclic)
        self.assertFalse(check["acyclic"])
        self.assertEqual(check["topological_order"], [])

    def test_payback_analysis_and_input_validation(self) -> None:
        report = compute_self_replication_report(target="all", repo_root=REPO_ROOT)
        payback = report["payback_analysis"]

        spool = payback["vs_commercial_spool"]
        self.assertAlmostEqual(spool["commercial_spool_usd_per_kg"], COMMERCIAL_SPOOL_USD_PER_KG, places=2)
        self.assertGreater(spool["estimated_electricity_usd_per_kg"], 0.0)
        self.assertLess(spool["net_savings_per_kg_usd"], COMMERCIAL_SPOOL_USD_PER_KG)
        self.assertGreater(spool["net_breakeven_kg"], spool["gross_breakeven_kg"])
        self.assertAlmostEqual(
            spool["gross_breakeven_kg"],
            round(spool["filament0_base_bom_usd"] / COMMERCIAL_SPOOL_USD_PER_KG, 2),
            places=2,
        )
        self.assertGreater(spool["breakeven_pet_bottles_1_5l"], 100)

        printer = payback["vs_commercial_closed_printer"]
        self.assertAlmostEqual(printer["commercial_closed_printer_usd"], COMMERCIAL_CLOSED_PRINTER_USD, places=2)
        self.assertGreater(printer["fab0_upfront_savings_usd"], 350.0)
        self.assertGreater(printer["fab0_savings_pct"], 50.0)
        self.assertLess(printer["daughter_fab0_bom_with_recycled_pet_usd"], printer["fab0_bom_usd"])
        self.assertEqual(printer["printers_to_payback_fab0_plus_filament0"], 1)

        trinity = payback["workshop_trinity_summary"]
        self.assertGreater(trinity["trinity_seed_bom_usd"], 0.0)
        self.assertGreaterEqual(trinity["daughter_fab0_units_to_recover_trinity_bom"], 1)

        # Human-readable formatter renders non-empty summary
        text_summary = format_self_rep_summary(report)
        self.assertIn(SELF_REP_REPORT_SCHEMA, text_summary)
        self.assertIn("fab-0", text_summary)

        # Invalid target / invalid constants raise ValueError
        with self.assertRaises(ValueError):
            compute_self_replication_report(target="unknown-bot")
        with self.assertRaises(ValueError):
            compute_self_replication_report(pet_grams_per_bottle=0.0)

    def test_fab0_v02_expansion_and_symlink_refusal(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            fake_root = pathlib.Path(td)
            for rel in (
                "hardware/node-0/node0_spec.json",
                "hardware/fab-0/fab0_spec.json",
                "hardware/filament-0/filament0_spec.json",
            ):
                dst = fake_root / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(REPO_ROOT / rel, dst)

            # Simulate expanded Fab-0 v0.2.0 (12 unique parts, 21 pieces, 461.62g, 24.0h, $271 BOM)
            fab_path = fake_root / "hardware/fab-0/fab0_spec.json"
            fab_spec = json.loads(fab_path.read_text(encoding="utf-8"))
            fab_spec["version"] = "0.2.0"
            fab_spec["bom_total_usd"] = 271.0
            fab_spec["printable_self_replication_parts"] = [
                {
                    "artifact_id": f"fab0_part_{i:02d}",
                    "display_name": f"Fab-0 Organ {i:02d}",
                    "material": "PETG",
                    "target_mass_g": 21.9819,
                    "print_time_min": 68.5714,
                    "quantity_per_printer": 2 if i < 9 else 1,
                }
                for i in range(12)
            ]
            fab_path.write_text(json.dumps(fab_spec, indent=2), encoding="utf-8")

            rep = compute_self_replication_report(target="fab-0", repo_root=fake_root)
            fab0 = rep["machines"]["fab-0"]
            self.assertEqual(fab0["printable_unique_parts"], 12)
            self.assertEqual(fab0["printable_part_count"], 21)
            self.assertAlmostEqual(fab0["printable_mass_g"], 461.62, delta=0.1)
            self.assertEqual(fab0["pet_bottles_1_5l"], 21)
            self.assertAlmostEqual(fab0["estimated_print_hours"], 24.0, delta=0.1)
            self.assertGreater(fab0["closure_mass_pct"], 0.0)
            self.assertLess(fab0["closure_mass_pct"], 100.0)

            # Refuse reading a symlinked spec file
            real_target = fake_root / "real_fab0.json"
            shutil.move(str(fab_path), str(real_target))
            os.symlink(str(real_target), str(fab_path))
            with self.assertRaises(ValueError):
                compute_self_replication_report(target="fab-0", repo_root=fake_root)


class TestUnifiedRwcCliSubprocess(unittest.TestCase):
    def test_cli_route_all_processes_and_strategies(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            env = _isolated_cli_env(td)
            for process, strategy in (
                ("pcb_smt", "balanced"),
                ("3dp_fdm", "local_first"),
                ("cnc_alu", "cheapest"),
                ("parts_bom", "fastest"),
            ):
                proc = _run_rwc_cli(
                    ["route", "--process", process, "--strategy", strategy, "--json"],
                    env=env,
                )
                payload = json.loads(proc.stdout)
                self.assertTrue(payload["ok"], msg=f"route failed for {process}/{strategy}: {payload}")
                self.assertEqual(payload["schema"], "rwrp.route_decision.v1")
                self.assertEqual(payload["process"], process)
                self.assertEqual(payload["strategy"], strategy)
                self.assertIsNotNone(payload["selected"])
                self.assertGreaterEqual(len(payload["ranked_candidates"]), 1)

            # Verify fail-closed >48V DC safety gate via CLI returns non-zero with structured JSON
            blocked = _run_rwc_cli(
                ["route", "--process", "pcb_smt", "--strategy", "balanced", "--voltage", "220", "--json"],
                env=env,
                check=False,
            )
            self.assertNotEqual(blocked.returncode, 0)
            blocked_json = json.loads(blocked.stdout)
            self.assertFalse(blocked_json["ok"])
            self.assertEqual(blocked_json["code"], "SAFETY_POLICY_BLOCKED")

    def test_cli_assembly_preset_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            env = _isolated_cli_env(td)
            proc = _run_rwc_cli(
                ["assembly", "--preset", "node0_full_kit", "--strategy", "balanced", "--json"],
                env=env,
            )
            asm = json.loads(proc.stdout)
            self.assertTrue(asm["ok"])
            self.assertEqual(asm["schema"], "rwrp.assembly_plan.v1")
            self.assertEqual(asm["assembly_id"], "node0_full_kit")
            self.assertEqual(asm["part_count"], 5)
            self.assertGreater(Decimal(asm["consolidation_savings_usd"]), Decimal("0.00"))
            self.assertGreater(int(asm["critical_path_lead_days"]), 0)

    def test_cli_self_rep_all_and_single_targets(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            env = _isolated_cli_env(td)
            proc_all = _run_rwc_cli(["self-rep", "--target", "all", "--json"], env=env)
            rep_all = json.loads(proc_all.stdout)
            self.assertTrue(rep_all["ok"])
            self.assertEqual(rep_all["schema"], SELF_REP_REPORT_SCHEMA)
            self.assertEqual(rep_all["summary"]["machine_count"], 4)
            self.assertTrue(rep_all["dependency_dag"]["acyclic"])

            for target in ALL_MACHINE_IDS:
                proc_one = _run_rwc_cli(["self-rep", "--target", target, "--json"], env=env)
                rep_one = json.loads(proc_one.stdout)
                self.assertTrue(rep_one["ok"])
                self.assertEqual(rep_one["target"], target)
                self.assertEqual(list(rep_one["machines"].keys()), [target])
                self.assertGreater(rep_one["machines"][target]["closure_mass_pct"], 0.0)
                self.assertLess(rep_one["machines"][target]["closure_mass_pct"], 100.0)

            # Non-JSON human summary also exits 0
            proc_human = _run_rwc_cli(["self-rep", "--target", "fab-0"], env=env)
            self.assertIn("fab-0", proc_human.stdout)

    def test_cli_probe_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            env = _isolated_cli_env(td)
            proc = _run_rwc_cli(["probe", "--json"], env=env)
            probe = json.loads(proc.stdout)
            self.assertTrue(probe["ok"])
            self.assertEqual(probe["schema"], "rwrp.provider_probe.v1")
            self.assertTrue(probe["zero_spend"])
            self.assertEqual(probe["total_providers"], 15)
            self.assertEqual(probe["registered_plugin_count"], 0)

            # Human-readable terminal outputs exit cleanly across all 4 commands
            self.assertIn("Selected:", _run_rwc_cli(["route", "--process", "3dp_fdm", "--strategy", "balanced"], env=env).stdout)
            self.assertIn("Parts routed:", _run_rwc_cli(["assembly", "--preset", "node0_full_kit"], env=env).stdout)
            self.assertIn("RWC Provider Probe", _run_rwc_cli(["probe"], env=env).stdout)


if __name__ == "__main__":
    unittest.main()
