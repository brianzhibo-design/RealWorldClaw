#!/usr/bin/env python3
"""Closed-loop tests connecting rwc_metrology.py calibration output to organ_primitives.py CAD compensation."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent.parent
sys.path.insert(0, str(HERE / "cad"))
sys.path.insert(0, str(REPO_ROOT / "software" / "soul-runtime"))

import organ_primitives as op  # noqa: E402
import rwc_metrology as met  # noqa: E402
import test_rwc_metrology as tmet  # noqa: E402


class TestCalibratedCadLoop(unittest.TestCase):
    def test_metrology_to_cad_compensation_closed_loop(self) -> None:
        with tempfile.TemporaryDirectory(prefix="rwc-cal-cad-") as td:
            root = Path(td) / "runtime"
            root.mkdir()
            tmet._seed_wo_runtime(root)
            photo = Path(td) / "top.jpg"
            photo.write_bytes(b"\xff\xd8\xff\xe0CALTEST\xff\xd9")

            # 1. Settle physical measurements (center hole 0.18mm undersized, outer XY 0.05mm undersized, Z 0.04mm short)
            res = met.settle_work_order(
                root,
                wo_filename="WO-20261227-001.json",
                measurements={
                    "overall_x_width_mm": 22.34,
                    "overall_y_length_mm": 32.16,
                    "dovetail_stub_z_height_mm": 5.76,
                    "center_pilot_hole_diameter_mm": 6.02,
                    "visual_defects": True,
                },
                photo_paths=[photo],
            )
            self.assertEqual(res["verdict"], "PASS")
            cal_file = root / "PRINTER_CALIBRATION.json"
            self.assertTrue(cal_file.exists())

            # 2. Load calibration offsets into organ_primitives & verify compensated CAD geometry
            loaded = op.load_calibration_offsets(cal_file, printer="Bambu Lab P2S", material="PLA", nozzle_mm=0.4)
            self.assertTrue(loaded["calibrated"])
            self.assertEqual(loaded["offsets_mm"]["inner_hole_mm"], 0.18)
            self.assertEqual(loaded["offsets_mm"]["z_mm"], 0.04)

            comp_cfg, diff = op.apply_dock_calibration(op.DOCK_CFG, loaded["offsets_mm"])
            self.assertEqual(comp_cfg["horn_center_d"], 6.38)
            self.assertEqual(comp_cfg["horn_m2_d"], 2.48)
            self.assertEqual(comp_cfg["root_h"], 5.84)
            self.assertIn("horn_center_d", diff)

            # 3. Verify CLI --dry-run-calibration & --emit-work-order work purely with stdlib
            wo_out = Path(td) / "WO-002-cal.json"
            proc = subprocess.run(
                [
                    sys.executable,
                    str(HERE / "cad" / "organ_primitives.py"),
                    "--calibration-file",
                    str(cal_file),
                    "--printer",
                    "Bambu Lab P2S",
                    "--material",
                    "PLA",
                    "--dry-run-calibration",
                    "--emit-work-order",
                    str(wo_out),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            payload = json.loads(proc.stdout)
            self.assertEqual(payload["compensated_dock_cfg"]["horn_center_d"], 6.38)
            self.assertTrue(wo_out.exists())

    def test_zero_offset_identity_and_insane_offset_rejected(self) -> None:
        unchanged, diff = op.apply_dock_calibration(op.DOCK_CFG, {})
        self.assertEqual(unchanged, op.DOCK_CFG)
        self.assertEqual(diff, {})

        with self.assertRaises(ValueError):
            op.apply_dock_calibration(op.DOCK_CFG, {"inner_hole_mm": 1.25})


if __name__ == "__main__":
    unittest.main()
