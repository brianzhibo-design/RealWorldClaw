#!/usr/bin/env python3
"""Unit tests for rwc_metrology.py: deterministic PASS/REWORK settlement, CAD compensation, and M2 integration."""
from __future__ import annotations

import json
import pathlib
import sys
import tempfile
import unittest

RUNTIME_DIR = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(RUNTIME_DIR))
import rwc_metrology as met  # noqa: E402
import rwc_soul as soul  # noqa: E402


def _seed_wo_runtime(root: pathlib.Path) -> pathlib.Path:
    (root / "IDENTITY.local.md").write_text((RUNTIME_DIR / "IDENTITY.template.md").read_text(encoding="utf-8"), encoding="utf-8")
    (root / "GOALS.json").write_text(json.dumps({
        "schema_version": "0.3", "updated_at": "2026-12-27T00:00:00Z", "north_star": "RWC sovereign physical-world embodiment",
        "goals": [{"id": "G2", "title": "First physical loop", "priority": 0, "status": "in_progress", "progress": 0.0,
                   "acceptance_criteria": ["verified"], "acceptance_evidence": None, "subgoals": []}],
    }), encoding="utf-8")
    (root / "WORLD_STATE.json").write_text(json.dumps({
        "schema_version": "0.1", "instance_id": "metrology-test", "updated_at": "2026-12-27T00:00:00Z",
        "hardware": {"primary_fabricator": {"model": "Bambu Lab P2S", "nozzle_mm": 0.4, "connection_mode": "offline",
                                            "actuation_policy": "read_only", "telemetry_verified": False,
                                            "telemetry_observed_at": None, "observed_nozzle_temp_c": None, "observed_bed_temp_c": None},
                     "hardware_built": True},
        "budget": {"account_bound": False, "currency": "USD", "single_tx_limit": "0.0000", "daily_limit": "0.0000",
                   "daily_spent": "0.0000", "last_spend_date": soul.utc_today(), "reserved_txs": {}, "committed_tx_ids": []},
        "safety_limits": {"max_nozzle_temp_c": 260.0, "max_bed_temp_c": 100.0, "telemetry_ttl_s": 300,
                          "require_human_for_physical_actuation": True, "estop_active": False},
        "watchdog": {"consecutive_failures": 0, "stagnant_steps": 0, "last_open_units": None, "last_total_units": None,
                     "best_open_units": None, "escalated": False, "escalation_id": None, "escalation_reason": None,
                     "used_review_hashes": []},
    }), encoding="utf-8")
    (root / "PROVEN_MEMORY.jsonl").write_text("", encoding="utf-8")
    (root / "WORK_ORDERS").mkdir(exist_ok=True)
    wo = {
        "id": "wo-20261227-001",
        "work_order_id": "WO-20261227-001",
        "status": "in_progress",
        "printer": {"model": "Bambu Lab P2S", "nozzle_mm": 0.4, "loaded_filament_material": "PLA"},
        "pre_registered_acceptance_criteria": {
            "overall_x_width_mm": {"nominal": 22.40, "pass_range_mm": [22.15, 22.65]},
            "overall_y_length_mm": {"nominal": 32.20, "pass_range_mm": [31.95, 32.45]},
            "dovetail_stub_z_height_mm": {"nominal": 5.80, "pass_range_mm": [5.60, 6.00]},
            "center_pilot_hole_diameter_mm": {"nominal": 6.20, "pass_range_mm": [5.85, 6.40]},
            "visual_defects": {"criterion": "0 corner warping"},
        },
        "acceptance_evidence": None,
        "verdict": "PENDING",
    }
    wo_path = root / "WORK_ORDERS" / "WO-20261227-001.json"
    wo_path.write_text(json.dumps(wo, indent=2), encoding="utf-8")
    return wo_path


class TestRWCMetrology(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="rwc-met-")
        self.root = pathlib.Path(self._tmp.name) / "runtime"
        self.root.mkdir()
        self.wo_path = _seed_wo_runtime(self.root)
        self.photo = pathlib.Path(self._tmp.name) / "part_top.jpg"
        self.photo.write_bytes(b"\xff\xd8\xff\xe0MOCK_JPEG_BYTES\xff\xd9")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_pass_settlement_calibration_and_digest_endorsement(self) -> None:
        # Uncalibrated baseline returns 0.0 offset
        pre = met.compute_compensated_dimension(
            self.root, printer_model="Bambu Lab P2S", material="PLA", nozzle_mm=0.4, axis="inner_hole_mm", nominal_mm=6.20
        )
        self.assertFalse(pre["calibrated"])
        self.assertEqual(pre["compensated_cad_mm"], 6.20)

        # Settle with real-looking measurements: hole undersized by -0.18mm (still inside [5.85, 6.40])
        res = met.settle_work_order(
            self.root,
            wo_filename="WO-20261227-001.json",
            measurements={
                "overall_x_width_mm": 22.34,
                "overall_y_length_mm": 32.16,
                "dovetail_stub_z_height_mm": 5.78,
                "center_pilot_hole_diameter_mm": 6.02,
                "visual_defects": True,
            },
            photo_paths=[self.photo],
            actual_time_min=14.0,
            actual_mass_g=1.92,
            human_minutes=3.5,
            record_memory_id="pm-acc-001",
        )
        self.assertEqual(res["verdict"], "PASS")
        self.assertEqual(res["status"], "accepted")
        self.assertEqual(res["memory_recorded"], "pm-acc-001")

        # Calibration recommends +0.18mm CAD compensation for future inner holes on Bambu Lab P2S | PLA | 0.4mm
        comp = met.compute_compensated_dimension(
            self.root, printer_model="Bambu Lab P2S", material="PLA", nozzle_mm=0.4, axis="inner_hole_mm", nominal_mm=6.20
        )
        self.assertTrue(comp["calibrated"])
        self.assertEqual(comp["cad_offset_mm"], 0.18)
        self.assertEqual(comp["compensated_cad_mm"], 6.38)

        # Verify rwc_soul.daily_digest now genuinely endorses the hardware milestone!
        good_rep = self.root / "t.json"
        good_rep.write_text('{"status":"PASS","passed":3,"failed":0,"errors":0}', encoding="utf-8")
        dig = soul.daily_digest(self.root, root=self.root, test_report=good_rep)
        self.assertIn("Includes verified physical hardware milestone", dig["hardware_note"])

    def test_rework_settlement_records_pitfall_and_blocks_hardware_endorsement(self) -> None:
        res = met.settle_work_order(
            self.root,
            wo_filename="WO-20261227-001.json",
            measurements={
                "overall_x_width_mm": 22.36,
                "overall_y_length_mm": 32.18,
                "dovetail_stub_z_height_mm": 5.79,
                "center_pilot_hole_diameter_mm": 5.65,  # Out of [5.85, 6.40] -> REWORK!
                "visual_defects": True,
            },
            photo_paths=[self.photo],
            record_memory_id="pm-pit-001",
        )
        self.assertEqual(res["verdict"], "REWORK")
        self.assertEqual(res["status"], "rejected")
        self.assertEqual(len(res["failures"]), 1)
        mems = soul.load_proven_memory(self.root)
        self.assertEqual(mems[0]["kind"], "pitfall")

        # Even though measurement failed, calibration STILL learns the -0.55mm hole shrinkage for next CAD revision!
        comp = met.compute_compensated_dimension(
            self.root, printer_model="Bambu Lab P2S", material="PLA", nozzle_mm=0.4, axis="inner_hole_mm", nominal_mm=6.20
        )
        self.assertEqual(comp["cad_offset_mm"], 0.55)

        # daily_digest MUST NOT claim hardware milestone on REWORK
        good_rep = self.root / "t.json"
        good_rep.write_text('{"status":"PASS","passed":3,"failed":0,"errors":0}', encoding="utf-8")
        dig = soul.daily_digest(self.root, root=self.root, test_report=good_rep)
        self.assertIn("awaiting accepted WORK_ORDERS/*.json", dig["hardware_note"])


if __name__ == "__main__":
    unittest.main()
