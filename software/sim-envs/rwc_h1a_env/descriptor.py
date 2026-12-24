#!/usr/bin/env python3
"""Canonical LeRobot `EnvDescriptor` and pure-stdlib kinematics/validation for RWC-H1A.

Locked 1:1 to:
- `software/rust-pilot/crates/rwc-brain/src/lerobot.rs` (25-D observation, 17-D action)
- `software/rust-pilot/crates/rwc-core/src/kin.rs` & `safety.rs` (joint limits, FK, velocity caps)
- `hardware/humanoid-a/description/{rwc_h1a.urdf,rwc_h1a.xml}` (actuators, sites, camera)

Design stage / host simulation notice:
Zero empirical physical servo dynamics identification has been performed yet.
All inertia, damping, and actuator bounds represent design-stage analytical / datasheet values.
"""

from __future__ import annotations

import json
import math
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence

ENV_DESCRIPTOR_SCHEMA = "rwc.sim_env_descriptor.v1"
ROBOT_TYPE = "rwc_h1a"
LEROBOT_CODEBASE_VERSION = "v3.0"
LEROBOT_IMAGE_KEY = "observation.images.head_rgb"

CAM_WIDTH = 320
CAM_HEIGHT = 240
CAM_CHANNELS = 3

DEFAULT_CONTROL_HZ = 20
DEFAULT_SIM_HZ = 200

OBS_STATE_DIM = 25
ACTION_DIM = 17

# Exact 25-D observation vector matching `OBS_STATE_NAMES` in `rwc-brain/src/lerobot.rs`.
OBS_STATE_NAMES: tuple[str, ...] = (
    "left_arm_s1_deg",
    "left_arm_s2_deg",
    "left_arm_s3_deg",
    "left_arm_s4_deg",
    "left_arm_s5_deg",
    "right_arm_s1_deg",
    "right_arm_s2_deg",
    "right_arm_s3_deg",
    "right_arm_s4_deg",
    "right_arm_s5_deg",
    "left_tcp_x_mm",
    "left_tcp_y_mm",
    "left_tcp_z_mm",
    "right_tcp_x_mm",
    "right_tcp_y_mm",
    "right_tcp_z_mm",
    "left_grip_width_mm",
    "left_grip_force_n",
    "right_grip_width_mm",
    "right_grip_force_n",
    "neck_yaw_deg",
    "neck_pitch_deg",
    "base_vx_mm_s",
    "base_vy_mm_s",
    "base_wz_deg_s",
)

# Exact 17-D action vector matching `ACTION_NAMES` in `rwc-brain/src/lerobot.rs`.
ACTION_NAMES: tuple[str, ...] = (
    "left_arm_target_s1_deg",
    "left_arm_target_s2_deg",
    "left_arm_target_s3_deg",
    "left_arm_target_s4_deg",
    "left_arm_target_s5_deg",
    "right_arm_target_s1_deg",
    "right_arm_target_s2_deg",
    "right_arm_target_s3_deg",
    "right_arm_target_s4_deg",
    "right_arm_target_s5_deg",
    "left_grip_cmd_width_mm",
    "right_grip_cmd_width_mm",
    "neck_target_yaw_deg",
    "neck_target_pitch_deg",
    "base_cmd_vx_mm_s",
    "base_cmd_vy_mm_s",
    "base_cmd_wz_deg_s",
)

# Canonical kinematic & safety constants from `kin.rs` and `safety.rs`.
SHOULDER_MM: tuple[float, float, float] = (176.0, 0.0, 605.0)
L_UPPER_MM = 95.0
L_FORE_MM = 90.0
L_WRIST_MM = 96.0
FINRAY_TCP_OFFSET_MM = 120.0
HARD_TCP_OFFSET_MM = 108.5

BASE_R_MM = 194.0
WHEEL_R_MM = 50.0
WHEEL_PHI_DEG: tuple[float, float, float, float] = (45.0, 135.0, 225.0, 315.0)

ARM_LIMITS_DEG: tuple[tuple[float, float], ...] = (
    (-20.0, 120.0),
    (-70.0, 5.0),
    (0.0, 105.0),
    (-90.0, 90.0),
    (-150.0, 150.0),
)
NECK_YAW_LIMIT_DEG: tuple[float, float] = (-90.0, 90.0)
NECK_PITCH_LIMIT_DEG: tuple[float, float] = (-35.0, 35.0)
GRIPPER_WIDTH_LIMIT_MM: tuple[float, float] = (0.0, 56.0)
GRIPPER_FORCE_FINRAY_MAX_N = 8.0
BASE_VX_LIMIT_MM_S: tuple[float, float] = (-150.0, 150.0)
BASE_VY_LIMIT_MM_S: tuple[float, float] = (-150.0, 150.0)
BASE_WZ_LIMIT_DEG_S: tuple[float, float] = (-45.0, 45.0)
WHEEL_CTRL_LIMIT_RAD_S: tuple[float, float] = (-4.712389, 4.712389)

ARM_MAX_SPEED_DEG_S = 60.0
NECK_MAX_SPEED_DEG_S = 90.0
GRIPPER_MAX_SPEED_MM_S = 40.0

POSE_REST_DEG: tuple[float, float, float, float, float] = (10.0, -6.0, 40.0, -40.0, 0.0)
POSE_READY_DEG: tuple[float, float, float, float, float] = (35.0, -8.0, 70.0, -15.0, 0.0)

ACTION_BOUNDS: tuple[tuple[float, float], ...] = (
    *ARM_LIMITS_DEG,
    *ARM_LIMITS_DEG,
    GRIPPER_WIDTH_LIMIT_MM,
    GRIPPER_WIDTH_LIMIT_MM,
    NECK_YAW_LIMIT_DEG,
    NECK_PITCH_LIMIT_DEG,
    BASE_VX_LIMIT_MM_S,
    BASE_VY_LIMIT_MM_S,
    BASE_WZ_LIMIT_DEG_S,
)

# Exact MJCF names in `hardware/humanoid-a/description/rwc_h1a.xml`.
MJCF_LEFT_ARM_JOINTS: tuple[str, ...] = ("j_l_s1", "j_l_s2", "j_l_s3", "j_l_s4", "j_l_s5")
MJCF_RIGHT_ARM_JOINTS: tuple[str, ...] = ("j_r_s1", "j_r_s2", "j_r_s3", "j_r_s4", "j_r_s5")
MJCF_NECK_JOINTS: tuple[str, ...] = ("j_neck_yaw", "j_neck_pitch")
MJCF_WHEEL_JOINTS: tuple[str, ...] = ("j_wheel_fr", "j_wheel_fl", "j_wheel_rl", "j_wheel_rr")
MJCF_FINGER_JOINTS: tuple[str, ...] = (
    "j_l_finger_a",
    "j_l_finger_b",
    "j_r_finger_a",
    "j_r_finger_b",
)

MJCF_LEFT_ARM_ACTUATORS: tuple[str, ...] = (
    "act_l_s1",
    "act_l_s2",
    "act_l_s3",
    "act_l_s4",
    "act_l_s5",
)
MJCF_RIGHT_ARM_ACTUATORS: tuple[str, ...] = (
    "act_r_s1",
    "act_r_s2",
    "act_r_s3",
    "act_r_s4",
    "act_r_s5",
)
MJCF_NECK_ACTUATORS: tuple[str, ...] = ("act_neck_yaw", "act_neck_pitch")
MJCF_GRIP_ACTUATORS: tuple[str, ...] = ("act_l_grip", "act_r_grip")
MJCF_WHEEL_ACTUATORS: tuple[str, ...] = (
    "act_wheel_fr",
    "act_wheel_fl",
    "act_wheel_rl",
    "act_wheel_rr",
)
MJCF_CAMERA_NAME = "head_rgb"
MJCF_TCP_SITES: tuple[str, str] = ("l_tcp_finray", "r_tcp_finray")

DESIGN_STAGE_DISCLAIMER = (
    "Design stage / simulation only: zero empirical physical servo dynamics identification has "
    "been performed. All inertia, damping, and actuator limits are analytical/datasheet estimates."
)


class EnvValidationError(ValueError):
    """Raised when an observation or action violates shape, finiteness, or safety limits."""


def _require_finite_seq(values: Sequence[float], expected_len: int, label: str) -> tuple[float, ...]:
    if len(values) != expected_len:
        raise EnvValidationError(f"{label} expected length {expected_len}, got {len(values)}")
    out: list[float] = []
    for i, raw in enumerate(values):
        if isinstance(raw, bool) or not isinstance(raw, (int, float)):
            raise EnvValidationError(f"{label}[{i}] must be numeric, got {type(raw).__name__}")
        val = float(raw)
        if not math.isfinite(val):
            raise EnvValidationError(f"{label}[{i}] must be finite (no NaN/Inf)")
        out.append(val)
    return tuple(out)


def validate_action(
    action: Sequence[float],
    *,
    clamp: bool = False,
) -> tuple[tuple[float, ...], int]:
    """Validate a 17-D action vector against canonical RWC-H1A bounds.

    Rejects wrong length, non-numeric values, and `NaN`/`Inf` unconditionally.
    When `clamp=False`, out-of-range dimensions raise `EnvValidationError`.
    When `clamp=True`, out-of-range dimensions are clamped and `(clamped_action, clamped_count)` is returned.
    """
    vec = _require_finite_seq(action, ACTION_DIM, "action")
    out: list[float] = []
    clamped_count = 0
    for name, val, (lo, hi) in zip(ACTION_NAMES, vec, ACTION_BOUNDS):
        if val < lo or val > hi:
            if not clamp:
                raise EnvValidationError(f"action {name!r}={val} outside bounds [{lo}, {hi}]")
            clamped_count += 1
            out.append(max(lo, min(hi, val)))
        else:
            out.append(val)
    return (tuple(out), clamped_count)


def validate_observation(obs_state: Sequence[float]) -> tuple[float, ...]:
    """Validate a 25-D `observation.state` vector for exact length and finiteness."""
    vec = _require_finite_seq(obs_state, OBS_STATE_DIM, "observation.state")
    if vec[16] < -1.0 or vec[16] > GRIPPER_WIDTH_LIMIT_MM[1] + 1.0:
        raise EnvValidationError(f"left_grip_width_mm out of plausible range: {vec[16]}")
    if vec[18] < -1.0 or vec[18] > GRIPPER_WIDTH_LIMIT_MM[1] + 1.0:
        raise EnvValidationError(f"right_grip_width_mm out of plausible range: {vec[18]}")
    if vec[17] < -0.5 or vec[19] < -0.5:
        raise EnvValidationError("gripper force cannot be negative")
    return vec


def _mat_mul(a: list[list[float]], b: list[list[float]]) -> list[list[float]]:
    out = [[0.0] * 4 for _ in range(4)]
    for i in range(4):
        for j in range(4):
            out[i][j] = sum(a[i][k] * b[k][j] for k in range(4))
    return out


def _rot_axis(
    axis: tuple[float, float, float], deg: float, origin: tuple[float, float, float]
) -> list[list[float]]:
    ax, ay, az = axis
    norm = math.sqrt(ax * ax + ay * ay + az * az)
    ux, uy, uz = ax / norm, ay / norm, az / norm
    rad = math.radians(deg)
    s, c = math.sin(rad), math.cos(rad)
    k = 1.0 - c
    r = [
        [c + ux * ux * k, ux * uy * k - uz * s, ux * uz * k + uy * s],
        [uy * ux * k + uz * s, c + uy * uy * k, uy * uz * k - ux * s],
        [uz * ux * k - uy * s, uz * uy * k + ux * s, c + uz * uz * k],
    ]
    m = [[0.0] * 4 for _ in range(4)]
    m[3][3] = 1.0
    ox, oy, oz = origin
    for i in range(3):
        for j in range(3):
            m[i][j] = r[i][j]
        m[i][3] = origin[i] - (r[i][0] * ox + r[i][1] * oy + r[i][2] * oz)
    return m


def _apply_mat4(m: list[list[float]], p: tuple[float, float, float]) -> tuple[float, float, float]:
    px, py, pz = p
    return (
        m[0][0] * px + m[0][1] * py + m[0][2] * pz + m[0][3],
        m[1][0] * px + m[1][1] * py + m[1][2] * pz + m[1][3],
        m[2][0] * px + m[2][1] * py + m[2][2] * pz + m[2][3],
    )


def arm_tcp_fk_mm(
    q_deg: Sequence[float],
    side: str,
    *,
    tool_offset_mm: float = FINRAY_TCP_OFFSET_MM,
) -> tuple[float, float, float]:
    """Exact 5-DOF arm forward kinematics matching `software/rust-pilot/crates/rwc-core/src/kin.rs`."""
    if side not in ("left", "right"):
        raise EnvValidationError(f"side must be 'left' or 'right', got {side!r}")
    q = _require_finite_seq(q_deg, 5, "q_deg")
    sx, sy, sz = SHOULDER_MM
    ze = sz - L_UPPER_MM
    zw = ze - L_FORE_MM
    zp = zw - L_WRIST_MM

    m1 = _rot_axis((1.0, 0.0, 0.0), q[0], (0.0, sy, sz))
    m2 = _mat_mul(m1, _rot_axis((0.0, 1.0, 0.0), q[1], (sx, sy, sz)))
    m3 = _mat_mul(m2, _rot_axis((1.0, 0.0, 0.0), q[2], (0.0, sy, ze)))
    m4 = _mat_mul(m3, _rot_axis((1.0, 0.0, 0.0), q[3], (0.0, sy, zw)))
    m5 = _mat_mul(m4, _rot_axis((0.0, 0.0, 1.0), q[4], (sx, sy, 0.0)))

    port_base = [
        [1.0, 0.0, 0.0, sx],
        [0.0, -1.0, 0.0, sy],
        [0.0, 0.0, -1.0, zp],
        [0.0, 0.0, 0.0, 1.0],
    ]
    trans_tool = [
        [1.0, 0.0, 0.0, 0.0],
        [0.0, 1.0, 0.0, 0.0],
        [0.0, 0.0, 1.0, float(tool_offset_mm)],
        [0.0, 0.0, 0.0, 1.0],
    ]
    tcp_m = _mat_mul(_mat_mul(m5, port_base), trans_tool)
    x, y, z = _apply_mat4(tcp_m, (0.0, 0.0, 0.0))
    if side == "left":
        x = -x
    return (x, y, z)


def base_vel_to_wheel_rad_s(
    vx_mm_s: float, vy_mm_s: float, wz_deg_s: float
) -> tuple[float, float, float, float]:
    """Convert planar omni-base velocity (`mm/s`, `deg/s`) to 4 wheel angular rates (`rad/s`)."""
    vx, vy, wz_deg = _require_finite_seq((vx_mm_s, vy_mm_s, wz_deg_s), 3, "base_vel")
    wz_rad = math.radians(wz_deg)
    lo, hi = WHEEL_CTRL_LIMIT_RAD_S
    rates: list[float] = []
    for phi_deg in WHEEL_PHI_DEG:
        phi = math.radians(phi_deg)
        v_tan = -math.sin(phi) * vx + math.cos(phi) * vy + BASE_R_MM * wz_rad
        omega = v_tan / WHEEL_R_MM
        rates.append(max(lo, min(hi, omega)))
    return (rates[0], rates[1], rates[2], rates[3])


def resolve_mjcf_path(*, prefer_tabletop: bool = True) -> Path:
    """Resolve `scene_tabletop.xml` (if present) or `rwc_h1a.xml` relative to repo or env."""
    env_xml = os.environ.get("RWC_H1A_MJCF_PATH")
    if env_xml:
        return Path(env_xml)

    candidates = (
        ("hardware/humanoid-a/description/scene_tabletop.xml", "hardware/humanoid-a/description/rwc_h1a.xml")
        if prefer_tabletop
        else ("hardware/humanoid-a/description/rwc_h1a.xml", "hardware/humanoid-a/description/scene_tabletop.xml")
    )
    here = Path(__file__).resolve()
    for parent in here.parents:
        for rel in candidates:
            path = parent / rel
            if path.is_file():
                return path
    return Path(candidates[-1])


@dataclass(frozen=True)
class RwcH1AEnvDescriptor:
    """LeRobot `SimRobot` / `EnvDescriptor`-aligned schema locked to `rwc-pilot` `lerobot.rs`."""

    schema: str = ENV_DESCRIPTOR_SCHEMA
    robot_type: str = ROBOT_TYPE
    codebase_version: str = LEROBOT_CODEBASE_VERSION
    control_hz: int = DEFAULT_CONTROL_HZ
    sim_hz: int = DEFAULT_SIM_HZ
    supports_command_hold: bool = True
    include_image: bool = False
    camera_key: str = LEROBOT_IMAGE_KEY
    camera_shape_hwc: tuple[int, int, int] = (CAM_HEIGHT, CAM_WIDTH, CAM_CHANNELS)
    observation_state_names: tuple[str, ...] = OBS_STATE_NAMES
    action_names: tuple[str, ...] = ACTION_NAMES
    action_bounds: tuple[tuple[float, float], ...] = ACTION_BOUNDS
    recompute_inertia: bool = False
    design_stage_disclaimer: str = DESIGN_STAGE_DISCLAIMER

    @property
    def substeps(self) -> int:
        return max(1, self.sim_hz // max(1, self.control_hz))

    def to_dict(self) -> dict[str, Any]:
        features: dict[str, Any] = {
            "observation.state": {
                "dtype": "float64",
                "shape": [len(self.observation_state_names)],
                "names": list(self.observation_state_names),
            },
            "action": {
                "dtype": "float64",
                "shape": [len(self.action_names)],
                "names": list(self.action_names),
                "bounds": [[lo, hi] for lo, hi in self.action_bounds],
            },
        }
        if self.include_image:
            features[self.camera_key] = {
                "dtype": "uint8",
                "shape": list(self.camera_shape_hwc),
                "names": ["height", "width", "channels"],
            }
        return {
            "schema": self.schema,
            "robot_type": self.robot_type,
            "codebase_version": self.codebase_version,
            "control_hz": self.control_hz,
            "sim_hz": self.sim_hz,
            "substeps": self.substeps,
            "supports_command_hold": self.supports_command_hold,
            "camera_key": self.camera_key,
            "camera_shape_hwc": list(self.camera_shape_hwc),
            "mjcf_load_options": {"recompute_inertia": self.recompute_inertia},
            "features": features,
            "design_stage_disclaimer": self.design_stage_disclaimer,
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), indent=2, sort_keys=True)
