#!/usr/bin/env python3
"""Pure-stdlib verification suite for `software/sim-envs/rwc_h1a_env/`.

Zero external dependencies required (`mujoco`, `genesis-world`, `torch`, `lerobot` are NOT required).
Cross-checks the 25-D observation / 17-D action contract directly against:
- `software/rust-pilot/crates/rwc-brain/src/lerobot.rs`
- `software/rust-pilot/crates/rwc-core/src/kin.rs`
- `hardware/humanoid-a/description/rwc_h1a.urdf`
- `hardware/humanoid-a/description/rwc_h1a.xml`
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import math
import re
import sys
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
SIM_ENVS_DIR = REPO_ROOT / "software" / "sim-envs"
PKG_DIR = SIM_ENVS_DIR / "rwc_h1a_env"
LEROBOT_RS_PATH = REPO_ROOT / "software" / "rust-pilot" / "crates" / "rwc-brain" / "src" / "lerobot.rs"
KIN_RS_PATH = REPO_ROOT / "software" / "rust-pilot" / "crates" / "rwc-core" / "src" / "kin.rs"
URDF_PATH = REPO_ROOT / "hardware" / "humanoid-a" / "description" / "rwc_h1a.urdf"
MJCF_PATH = REPO_ROOT / "hardware" / "humanoid-a" / "description" / "rwc_h1a.xml"

if str(SIM_ENVS_DIR) not in sys.path:
    sys.path.insert(0, str(SIM_ENVS_DIR))

from rwc_h1a_env import (  # noqa: E402
    ACTION_DIM,
    ACTION_NAMES,
    ARM_LIMITS_DEG,
    ENV_DESCRIPTOR_SCHEMA,
    GRIPPER_WIDTH_LIMIT_MM,
    LEROBOT_IMAGE_KEY,
    NECK_PITCH_LIMIT_DEG,
    NECK_YAW_LIMIT_DEG,
    OBS_STATE_DIM,
    OBS_STATE_NAMES,
    ROBOT_TYPE,
    EnvValidationError,
    GenesisRwcEnv,
    LeRobotSimRobotAdapter,
    MuJoCoRwcEnv,
    OfflineKinematicEnv,
    RwcH1AEnvDescriptor,
    arm_tcp_fk_mm,
    base_vel_to_wheel_rad_s,
    make_sim_robot,
    resolve_mjcf_path,
    validate_action,
    validate_observation,
)
from rwc_h1a_env.descriptor import (  # noqa: E402
    MJCF_CAMERA_NAME,
    MJCF_GRIP_ACTUATORS,
    MJCF_LEFT_ARM_ACTUATORS,
    MJCF_NECK_ACTUATORS,
    MJCF_RIGHT_ARM_ACTUATORS,
    MJCF_TCP_SITES,
    MJCF_WHEEL_ACTUATORS,
)


def _extract_rust_str_array(source: str, const_name: str) -> tuple[str, ...]:
    pat = rf"pub const {re.escape(const_name)}:\s*\[&str;\s*[A-Z0-9_]+\]\s*=\s*\[(.*?)\];"
    m = re.search(pat, source, flags=re.S)
    if not m:
        raise AssertionError(f"could not find {const_name} in Rust source")
    return tuple(re.findall(r'"([^"]+)"', m.group(1)))


class SimEnvContractAndBackendTests(unittest.TestCase):
    def test_lerobot_rs_25d_obs_and_17d_action_exact_parity(self) -> None:
        self.assertTrue(LEROBOT_RS_PATH.is_file(), f"missing {LEROBOT_RS_PATH}")
        rs_text = LEROBOT_RS_PATH.read_text(encoding="utf-8")

        rs_obs = _extract_rust_str_array(rs_text, "OBS_STATE_NAMES")
        rs_act = _extract_rust_str_array(rs_text, "ACTION_NAMES")

        self.assertEqual(len(rs_obs), OBS_STATE_DIM)
        self.assertEqual(len(rs_act), ACTION_DIM)
        self.assertEqual(OBS_STATE_NAMES, rs_obs)
        self.assertEqual(ACTION_NAMES, rs_act)
        self.assertIn(f'LEROBOT_ROBOT_TYPE: &str = "{ROBOT_TYPE}"', rs_text)
        self.assertIn(f'LEROBOT_IMAGE_KEY: &str = "{LEROBOT_IMAGE_KEY}"', rs_text)

    def test_urdf_limits_and_mjcf_actuator_site_camera_parity(self) -> None:
        self.assertTrue(URDF_PATH.is_file())
        self.assertTrue(MJCF_PATH.is_file())
        urdf_root = ET.parse(URDF_PATH).getroot()
        urdf_limits: dict[str, tuple[float, float]] = {}
        for j in urdf_root.findall("joint"):
            lim = j.find("limit")
            if lim is not None and "lower" in lim.attrib and "upper" in lim.attrib:
                urdf_limits[j.attrib["name"]] = (
                    float(lim.attrib["lower"]),
                    float(lim.attrib["upper"]),
                )

        # Verify neck + 5-DOF left/right arm limits match URDF radians within 1e-4 rad.
        for jname, (lo_deg, hi_deg) in (
            ("j_neck_yaw", NECK_YAW_LIMIT_DEG),
            ("j_neck_pitch", NECK_PITCH_LIMIT_DEG),
        ):
            u_lo, u_hi = urdf_limits[jname]
            self.assertAlmostEqual(math.radians(lo_deg), u_lo, places=4)
            self.assertAlmostEqual(math.radians(hi_deg), u_hi, places=4)

        for idx, (lo_deg, hi_deg) in enumerate(ARM_LIMITS_DEG, start=1):
            for side_prefix in ("j_r_s", "j_l_s"):
                u_lo, u_hi = urdf_limits[f"{side_prefix}{idx}"]
                self.assertAlmostEqual(math.radians(lo_deg), u_lo, places=4)
                self.assertAlmostEqual(math.radians(hi_deg), u_hi, places=4)

        # Finger limits in URDF are half-width [0, 0.028] m == GRIPPER_WIDTH_LIMIT_MM * 0.0005.
        for fname in ("j_l_finger_a", "j_l_finger_b", "j_r_finger_a", "j_r_finger_b"):
            u_lo, u_hi = urdf_limits[fname]
            self.assertAlmostEqual(GRIPPER_WIDTH_LIMIT_MM[0] * 0.0005, u_lo, places=6)
            self.assertAlmostEqual(GRIPPER_WIDTH_LIMIT_MM[1] * 0.0005, u_hi, places=6)

        # Cross-check exact MJCF actuators, TCP sites, and camera name.
        mjcf_root = ET.parse(MJCF_PATH).getroot()
        act_names = {el.attrib["name"] for el in mjcf_root.findall("./actuator/*")}
        for expected in (
            *MJCF_LEFT_ARM_ACTUATORS,
            *MJCF_RIGHT_ARM_ACTUATORS,
            *MJCF_NECK_ACTUATORS,
            *MJCF_GRIP_ACTUATORS,
            *MJCF_WHEEL_ACTUATORS,
        ):
            self.assertIn(expected, act_names)

        site_names = {el.attrib.get("name", "") for el in mjcf_root.iter("site")}
        for site in MJCF_TCP_SITES:
            self.assertIn(site, site_names)

        cam_names = {el.attrib.get("name", "") for el in mjcf_root.iter("camera")}
        self.assertIn(MJCF_CAMERA_NAME, cam_names)

        # Cross-check kin.rs constants exist.
        kin_text = KIN_RS_PATH.read_text(encoding="utf-8")
        self.assertIn("pub const BASE_R: f64 = 194.0;", kin_text)
        self.assertIn("pub const WHEEL_R: f64 = 50.0;", kin_text)

    def test_descriptor_fk_ik_and_validation(self) -> None:
        desc = RwcH1AEnvDescriptor(include_image=True)
        payload = desc.to_dict()
        self.assertEqual(payload["schema"], ENV_DESCRIPTOR_SCHEMA)
        self.assertEqual(payload["robot_type"], ROBOT_TYPE)
        self.assertTrue(payload["supports_command_hold"])
        self.assertFalse(payload["mjcf_load_options"]["recompute_inertia"])
        self.assertEqual(payload["features"]["observation.state"]["shape"], [OBS_STATE_DIM])
        self.assertEqual(payload["features"]["action"]["shape"], [ACTION_DIM])
        self.assertEqual(payload["features"][LEROBOT_IMAGE_KEY]["shape"], [240, 320, 3])
        self.assertEqual(desc.substeps, 10)
        self.assertTrue(resolve_mjcf_path().is_file())

        # Zero-pose analytical FK: right TCP = [176, 0, 605 - 95 - 90 - 96 - 120] = [176, 0, 204] mm.
        r0 = arm_tcp_fk_mm([0.0, 0.0, 0.0, 0.0, 0.0], "right")
        l0 = arm_tcp_fk_mm([0.0, 0.0, 0.0, 0.0, 0.0], "left")
        self.assertAlmostEqual(r0[0], 176.0, places=6)
        self.assertAlmostEqual(r0[1], 0.0, places=6)
        self.assertAlmostEqual(r0[2], 204.0, places=6)
        self.assertAlmostEqual(l0[0], -r0[0], places=6)
        self.assertAlmostEqual(l0[1], r0[1], places=6)
        self.assertAlmostEqual(l0[2], r0[2], places=6)

        # Omni wheel IK symmetry: pure +wz gives equal positive rad/s on all 4 wheels.
        w_rot = base_vel_to_wheel_rad_s(0.0, 0.0, 30.0)
        self.assertTrue(all(abs(w - w_rot[0]) < 1e-9 and w > 0.0 for w in w_rot))

        # Validation rejects NaN, Inf, wrong length, and out-of-bounds when clamp=False.
        valid_act = [0.0] * ACTION_DIM
        clamped, cnt = validate_action(valid_act, clamp=False)
        self.assertEqual(cnt, 0)
        self.assertEqual(len(clamped), ACTION_DIM)

        bad_nan = list(valid_act)
        bad_nan[3] = float("nan")
        with self.assertRaises(EnvValidationError):
            validate_action(bad_nan, clamp=True)

        bad_oob = list(valid_act)
        bad_oob[0] = 999.0
        with self.assertRaises(EnvValidationError):
            validate_action(bad_oob, clamp=False)
        clamped_oob, cnt_oob = validate_action(bad_oob, clamp=True)
        self.assertEqual(cnt_oob, 1)
        self.assertEqual(clamped_oob[0], ARM_LIMITS_DEG[0][1])

        with self.assertRaises(EnvValidationError):
            validate_observation([0.0] * (OBS_STATE_DIM - 1))

    def test_offline_env_and_lerobot_sim_robot_adapter_determinism(self) -> None:
        def _rollout(seed: int) -> tuple[list[float], dict[str, Any]]:
            env = OfflineKinematicEnv(descriptor=RwcH1AEnvDescriptor(include_image=True))
            obs0 = env.reset(seed=seed, pose="ready")
            self.assertEqual(len(obs0["observation.state"]), OBS_STATE_DIM)
            self.assertEqual(len(obs0[LEROBOT_IMAGE_KEY]["bytes"]), 240 * 320 * 3)

            target = list(env.hold_action())
            target[5] = 200.0  # intentionally out of range -> clamped to 120.0 deg
            target[11] = 4.0  # close right gripper -> triggers FinRay soft force <= 8.0 N
            target[14] = 80.0
            last_info: dict[str, Any] = {}
            obs = obs0
            for _ in range(15):
                obs, reward, term, trunc, last_info = env.step(target)
                self.assertEqual(reward, 0.0)
                self.assertFalse(term)
                self.assertFalse(trunc)
            env.close()
            return (obs["observation.state"], last_info)

        s1, info1 = _rollout(7)
        s2, info2 = _rollout(7)
        self.assertEqual(s1, s2)
        self.assertEqual(info1["clamped_dims"], 1)
        self.assertEqual(info2["clamped_dims"], 1)
        self.assertGreater(s1[5], 35.0)
        self.assertLessEqual(s1[19], 8.0)

        # LeRobotSimRobotAdapter facade checks.
        robot = make_sim_robot("offline")
        self.assertIsInstance(robot, LeRobotSimRobotAdapter)
        self.assertEqual(len(robot.observation_features), OBS_STATE_DIM)
        self.assertEqual(len(robot.action_features), ACTION_DIM)
        self.assertTrue(robot.supports_command_hold)

        with self.assertRaises(RuntimeError):
            robot.get_observation()

        obs0 = robot.connect(seed=1, pose="ready")
        self.assertEqual(len(obs0["observation.state"]), OBS_STATE_DIM)
        self.assertAlmostEqual(obs0["right_arm_s1_deg"], 35.0, places=6)

        held = robot.hold()
        self.assertEqual(held["base_cmd_vx_mm_s"], 0.0)
        self.assertEqual(held["right_arm_target_s1_deg"], 35.0)

        # Named dict send_action + missing-key guard.
        held["right_arm_target_s1_deg"] = 45.0
        applied = robot.send_action(held)
        self.assertEqual(applied["right_arm_target_s1_deg"], 45.0)
        self.assertGreater(robot.get_observation()["right_arm_s1_deg"], 35.0)

        with self.assertRaises(EnvValidationError):
            robot.send_action({"right_arm_target_s1_deg": 40.0})

        robot.disconnect()
        self.assertFalse(robot.is_connected)

    def test_optional_mujoco_and_genesis_guards_and_inertia_flag(self) -> None:
        # Genesis morph builder MUST always enforce recompute_inertia=False.
        morph_kwargs = GenesisRwcEnv.build_morph_kwargs(MJCF_PATH)
        self.assertIs(morph_kwargs["recompute_inertia"], False)
        self.assertEqual(Path(morph_kwargs["file"]), MJCF_PATH)

        if importlib.util.find_spec("mujoco") is None:
            with self.assertRaises(ImportError) as ctx_mj:
                MuJoCoRwcEnv(mjcf_path=MJCF_PATH)
            self.assertIn("pip install mujoco", str(ctx_mj.exception))
        else:
            env = MuJoCoRwcEnv(mjcf_path=MJCF_PATH)
            obs = env.reset(pose="ready")
            self.assertEqual(len(obs["observation.state"]), OBS_STATE_DIM)
            obs2, _, _, _, info = env.step(env.hold_action())
            self.assertEqual(len(obs2["observation.state"]), OBS_STATE_DIM)
            self.assertEqual(info["backend"], "mujoco")
            env.close()

        if importlib.util.find_spec("genesis") is None:
            with self.assertRaises(ImportError) as ctx_gs:
                GenesisRwcEnv(mjcf_path=MJCF_PATH)
            self.assertIn("pip install genesis-world", str(ctx_gs.exception))

    def test_sources_compile_cleanly_and_hygiene(self) -> None:
        py_files = sorted(PKG_DIR.rglob("*.py"))
        self.assertGreaterEqual(len(py_files), 4)
        user_path_prefix = "/" + "Users" + "/"
        for p in py_files:
            txt = p.read_text(encoding="utf-8")
            compile(txt, str(p), "exec")
            self.assertNotIn(user_path_prefix, txt, f"local path leaked in {p}")
            self.assertIsNone(re.search(r"\b[ABC]-[0-9]{2}\b", txt), f"review ID leaked in {p}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Verify software/sim-envs/rwc_h1a_env contracts & backends.")
    ap.add_argument("--json", action="store_true", help="emit deterministic JSON report")
    args = ap.parse_args(argv)

    suite = unittest.defaultTestLoader.loadTestsFromTestCase(SimEnvContractAndBackendTests)
    runner = unittest.TextTestRunner(
        stream=sys.stderr if args.json else sys.stdout,
        verbosity=1 if args.json else 2,
    )
    result = runner.run(suite)
    desc = RwcH1AEnvDescriptor()
    summary: dict[str, Any] = {
        "ok": result.wasSuccessful(),
        "schema": desc.schema,
        "robot_type": desc.robot_type,
        "obs_dim": OBS_STATE_DIM,
        "action_dim": ACTION_DIM,
        "recompute_inertia": desc.recompute_inertia,
        "supports_command_hold": desc.supports_command_hold,
        "mujoco_installed": importlib.util.find_spec("mujoco") is not None,
        "genesis_installed": importlib.util.find_spec("genesis") is not None,
        "tests_run": result.testsRun,
        "failures": len(result.failures),
        "errors": len(result.errors),
    }
    if args.json:
        print(json.dumps(summary, indent=2, sort_keys=True))
    return 0 if summary["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
