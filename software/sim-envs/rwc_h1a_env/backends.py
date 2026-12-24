#!/usr/bin/env python3
"""Pluggable simulation backends and LeRobot `SimRobot` facade for RealWorldClaw RWC-H1A.

- `OfflineKinematicEnv`: 100% pure Python stdlib deterministic backend (zero external installs).
- `MuJoCoRwcEnv`: lazy-imports `mujoco` and loads `scene_tabletop.xml` or `rwc_h1a.xml`.
- `GenesisRwcEnv`: lazy-imports `genesis` (`v1.7+`) with explicit `recompute_inertia=False`.
- `LeRobotSimRobotAdapter`: thin `SimRobot`-compatible facade over any of the 3 backends.

Design stage / host simulation notice:
Zero empirical physical servo dynamics identification has occurred yet; all physics parameters
are analytical / datasheet estimates.
"""

from __future__ import annotations

import math
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any, Mapping, Sequence

from .descriptor import (
    ACTION_DIM,
    ACTION_NAMES,
    ARM_MAX_SPEED_DEG_S,
    CAM_CHANNELS,
    CAM_HEIGHT,
    CAM_WIDTH,
    GRIPPER_FORCE_FINRAY_MAX_N,
    GRIPPER_MAX_SPEED_MM_S,
    GRIPPER_WIDTH_LIMIT_MM,
    LEROBOT_IMAGE_KEY,
    MJCF_CAMERA_NAME,
    MJCF_FINGER_JOINTS,
    MJCF_GRIP_ACTUATORS,
    MJCF_LEFT_ARM_ACTUATORS,
    MJCF_LEFT_ARM_JOINTS,
    MJCF_NECK_ACTUATORS,
    MJCF_NECK_JOINTS,
    MJCF_RIGHT_ARM_ACTUATORS,
    MJCF_RIGHT_ARM_JOINTS,
    MJCF_TCP_SITES,
    MJCF_WHEEL_ACTUATORS,
    NECK_MAX_SPEED_DEG_S,
    OBS_STATE_NAMES,
    POSE_READY_DEG,
    POSE_REST_DEG,
    ROBOT_TYPE,
    EnvValidationError,
    RwcH1AEnvDescriptor,
    arm_tcp_fk_mm,
    base_vel_to_wheel_rad_s,
    resolve_mjcf_path,
    validate_action,
    validate_observation,
)


def _step_toward(current: float, target: float, max_delta: float) -> float:
    diff = target - current
    if abs(diff) <= max_delta:
        return target
    return current + math.copysign(max_delta, diff)


class RwcH1AEnvBackend(ABC):
    """Common minimal RL / VLA step interface across Offline, MuJoCo, and Genesis backends."""

    descriptor: RwcH1AEnvDescriptor

    @abstractmethod
    def reset(self, *, seed: int | None = None, pose: str = "ready") -> dict[str, Any]:
        """Reset simulation state and return initial observation dict."""

    @abstractmethod
    def step(
        self, action: Sequence[float]
    ) -> tuple[dict[str, Any], float, bool, bool, dict[str, Any]]:
        """Apply a 17-D action vector and return `(obs, reward, terminated, truncated, info)`."""

    @abstractmethod
    def get_observation(self) -> dict[str, Any]:
        """Return current observation dict containing canonical 25-D `observation.state`."""

    def hold_action(self) -> tuple[float, ...]:
        """Return a safe zero-base-velocity hold action matching current joint & gripper state."""
        state = self.get_observation()["observation.state"]
        return (
            state[0],
            state[1],
            state[2],
            state[3],
            state[4],
            state[5],
            state[6],
            state[7],
            state[8],
            state[9],
            state[16],
            state[18],
            state[20],
            state[21],
            0.0,
            0.0,
            0.0,
        )

    @abstractmethod
    def close(self) -> None:
        """Release any simulator resources."""


class OfflineKinematicEnv(RwcH1AEnvBackend):
    """Zero-dependency pure-stdlib deterministic RWC-H1A kinematic backend."""

    def __init__(
        self,
        *,
        descriptor: RwcH1AEnvDescriptor | None = None,
        max_episode_steps: int = 400,
    ) -> None:
        self.descriptor = descriptor or RwcH1AEnvDescriptor()
        self.max_episode_steps = max(1, int(max_episode_steps))
        self._left_q = list(POSE_READY_DEG)
        self._right_q = list(POSE_READY_DEG)
        self._neck = [0.0, 0.0]
        self._grip_w = [56.0, 56.0]
        self._grip_f = [0.0, 0.0]
        self._base_vel = [0.0, 0.0, 0.0]
        self._step_idx = 0
        self._seed = 0
        self._closed = False

    def reset(self, *, seed: int | None = None, pose: str = "ready") -> dict[str, Any]:
        self._closed = False
        self._seed = 0 if seed is None else int(seed)
        init_q = POSE_REST_DEG if pose == "rest" else POSE_READY_DEG
        self._left_q = list(init_q)
        self._right_q = list(init_q)
        self._neck = [0.0, 0.0]
        self._grip_w = [56.0, 56.0]
        self._grip_f = [0.0, 0.0]
        self._base_vel = [0.0, 0.0, 0.0]
        self._step_idx = 0
        return self.get_observation()

    def _render_synthetic_rgb(self) -> bytes:
        # Lightweight deterministic 320x240x3 RGB pattern encoding step index without numpy.
        r_byte = (32 + (self._step_idx * 5)) & 0xFF
        g_byte = (48 + (self._seed * 7)) & 0xFF
        b_byte = 64
        return bytes((r_byte, g_byte, b_byte)) * (CAM_HEIGHT * CAM_WIDTH)

    def get_observation(self) -> dict[str, Any]:
        l_tcp = arm_tcp_fk_mm(self._left_q, "left")
        r_tcp = arm_tcp_fk_mm(self._right_q, "right")
        state = (
            self._left_q[0],
            self._left_q[1],
            self._left_q[2],
            self._left_q[3],
            self._left_q[4],
            self._right_q[0],
            self._right_q[1],
            self._right_q[2],
            self._right_q[3],
            self._right_q[4],
            round(l_tcp[0], 4),
            round(l_tcp[1], 4),
            round(l_tcp[2], 4),
            round(r_tcp[0], 4),
            round(r_tcp[1], 4),
            round(r_tcp[2], 4),
            round(self._grip_w[0], 4),
            round(self._grip_f[0], 4),
            round(self._grip_w[1], 4),
            round(self._grip_f[1], 4),
            round(self._neck[0], 4),
            round(self._neck[1], 4),
            round(self._base_vel[0], 4),
            round(self._base_vel[1], 4),
            round(self._base_vel[2], 4),
        )
        validate_observation(state)
        obs: dict[str, Any] = {
            "observation.state": list(state),
            "step": self._step_idx,
            "t_s": round(self._step_idx / float(self.descriptor.control_hz), 6),
        }
        if self.descriptor.include_image:
            obs[LEROBOT_IMAGE_KEY] = {
                "shape": [CAM_HEIGHT, CAM_WIDTH, CAM_CHANNELS],
                "dtype": "uint8",
                "bytes": self._render_synthetic_rgb(),
            }
        return obs

    def step(
        self, action: Sequence[float]
    ) -> tuple[dict[str, Any], float, bool, bool, dict[str, Any]]:
        if self._closed:
            raise RuntimeError("OfflineKinematicEnv is closed; call reset() first")
        clamped, clamped_count = validate_action(action, clamp=True)
        dt = 1.0 / float(self.descriptor.control_hz)
        max_arm_d = ARM_MAX_SPEED_DEG_S * dt
        max_neck_d = NECK_MAX_SPEED_DEG_S * dt
        max_grip_d = GRIPPER_MAX_SPEED_MM_S * dt

        for i in range(5):
            self._left_q[i] = _step_toward(self._left_q[i], clamped[i], max_arm_d)
            self._right_q[i] = _step_toward(self._right_q[i], clamped[5 + i], max_arm_d)

        self._grip_w[0] = _step_toward(self._grip_w[0], clamped[10], max_grip_d)
        self._grip_w[1] = _step_toward(self._grip_w[1], clamped[11], max_grip_d)
        # Simulated soft-tip FinRay compliance ramp when jaw closes near zero width (<= 8.0 N cap).
        for idx in (0, 1):
            if self._grip_w[idx] < 10.0:
                self._grip_f[idx] = min(GRIPPER_FORCE_FINRAY_MAX_N, (10.0 - self._grip_w[idx]) * 0.8)
            else:
                self._grip_f[idx] = 0.0

        self._neck[0] = _step_toward(self._neck[0], clamped[12], max_neck_d)
        self._neck[1] = _step_toward(self._neck[1], clamped[13], max_neck_d)
        self._base_vel = [clamped[14], clamped[15], clamped[16]]
        self._step_idx += 1

        obs = self.get_observation()
        truncated = self._step_idx >= self.max_episode_steps
        info = {
            "backend": "offline_kinematic",
            "clamped_dims": clamped_count,
            "applied_action": list(clamped),
            "simulation": True,
        }
        return (obs, 0.0, False, truncated, info)

    def close(self) -> None:
        self._closed = True


class MuJoCoRwcEnv(RwcH1AEnvBackend):
    """Thin MuJoCo wrapper lazy-importing `mujoco` only when instantiated."""

    def __init__(
        self,
        *,
        mjcf_path: str | Path | None = None,
        prefer_tabletop: bool = True,
        descriptor: RwcH1AEnvDescriptor | None = None,
        max_episode_steps: int = 400,
    ) -> None:
        try:
            import mujoco  # type: ignore[import-not-found]
        except ImportError as exc:
            raise ImportError(
                "MuJoCoRwcEnv requires optional dependency `mujoco` (`pip install mujoco`). "
                "Use `OfflineKinematicEnv` / `make_sim_robot('offline')` for zero-dependency runs."
            ) from exc

        self._mj = mujoco
        self.descriptor = descriptor or RwcH1AEnvDescriptor()
        self.max_episode_steps = max(1, int(max_episode_steps))
        self.mjcf_path = Path(mjcf_path) if mjcf_path is not None else resolve_mjcf_path(
            prefer_tabletop=prefer_tabletop
        )
        self.model = mujoco.MjModel.from_xml_path(str(self.mjcf_path))
        self.data = mujoco.MjData(self.model)
        self._renderer: Any = None
        self._step_idx = 0
        self._last_base_vel = (0.0, 0.0, 0.0)
        self._resolve_ids()
        self.reset()

    def _resolve_ids(self) -> None:
        mj = self._mj
        self._jnt_qpos = {
            name: int(self.model.jnt_qposadr[mj.mj_name2id(self.model, mj.mjtObj.mjOBJ_JOINT, name)])
            for name in (
                *MJCF_LEFT_ARM_JOINTS,
                *MJCF_RIGHT_ARM_JOINTS,
                *MJCF_NECK_JOINTS,
                *MJCF_FINGER_JOINTS,
            )
        }
        self._act_id = {
            name: int(mj.mj_name2id(self.model, mj.mjtObj.mjOBJ_ACTUATOR, name))
            for name in (
                *MJCF_LEFT_ARM_ACTUATORS,
                *MJCF_RIGHT_ARM_ACTUATORS,
                *MJCF_NECK_ACTUATORS,
                *MJCF_GRIP_ACTUATORS,
                *MJCF_WHEEL_ACTUATORS,
            )
        }
        self._site_id = {
            name: int(mj.mj_name2id(self.model, mj.mjtObj.mjOBJ_SITE, name))
            for name in MJCF_TCP_SITES
        }

    def reset(self, *, seed: int | None = None, pose: str = "ready") -> dict[str, Any]:
        del seed
        mj = self._mj
        mj.mj_resetData(self.model, self.data)
        candidates = (pose, "ready_manipulate", "home") if pose == "ready" else (pose, "home")
        for key_name in candidates:
            key_id = mj.mj_name2id(self.model, mj.mjtObj.mjOBJ_KEY, key_name)
            if key_id >= 0:
                mj.mj_resetDataKeyframe(self.model, self.data, key_id)
                break
        mj.mj_forward(self.model, self.data)
        self._step_idx = 0
        self._last_base_vel = (0.0, 0.0, 0.0)
        return self.get_observation()

    def get_observation(self) -> dict[str, Any]:
        qpos = self.data.qpos
        l_arm = [math.degrees(float(qpos[self._jnt_qpos[j]])) for j in MJCF_LEFT_ARM_JOINTS]
        r_arm = [math.degrees(float(qpos[self._jnt_qpos[j]])) for j in MJCF_RIGHT_ARM_JOINTS]
        neck = [math.degrees(float(qpos[self._jnt_qpos[j]])) for j in MJCF_NECK_JOINTS]
        l_w_mm = max(0.0, min(GRIPPER_WIDTH_LIMIT_MM[1], float(qpos[self._jnt_qpos["j_l_finger_a"]]) * 2000.0))
        r_w_mm = max(0.0, min(GRIPPER_WIDTH_LIMIT_MM[1], float(qpos[self._jnt_qpos["j_r_finger_a"]]) * 2000.0))
        l_tcp = [float(v) * 1000.0 for v in self.data.site_xpos[self._site_id["l_tcp_finray"]]]
        r_tcp = [float(v) * 1000.0 for v in self.data.site_xpos[self._site_id["r_tcp_finray"]]]

        state = (
            *l_arm,
            *r_arm,
            *l_tcp,
            *r_tcp,
            l_w_mm,
            0.0,
            r_w_mm,
            0.0,
            neck[0],
            neck[1],
            self._last_base_vel[0],
            self._last_base_vel[1],
            self._last_base_vel[2],
        )
        validate_observation(state)
        obs: dict[str, Any] = {
            "observation.state": list(state),
            "step": self._step_idx,
            "t_s": float(self.data.time),
        }
        if self.descriptor.include_image:
            if self._renderer is None:
                self._renderer = self._mj.Renderer(self.model, height=CAM_HEIGHT, width=CAM_WIDTH)
            self._renderer.update_scene(self.data, camera=MJCF_CAMERA_NAME)
            obs[LEROBOT_IMAGE_KEY] = self._renderer.render()
        return obs

    def step(
        self, action: Sequence[float]
    ) -> tuple[dict[str, Any], float, bool, bool, dict[str, Any]]:
        clamped, clamped_count = validate_action(action, clamp=True)
        for i, act_name in enumerate(MJCF_LEFT_ARM_ACTUATORS):
            self.data.ctrl[self._act_id[act_name]] = math.radians(clamped[i])
        for i, act_name in enumerate(MJCF_RIGHT_ARM_ACTUATORS):
            self.data.ctrl[self._act_id[act_name]] = math.radians(clamped[5 + i])
        self.data.ctrl[self._act_id["act_l_grip"]] = clamped[10] * 0.0005
        self.data.ctrl[self._act_id["act_r_grip"]] = clamped[11] * 0.0005
        self.data.ctrl[self._act_id["act_neck_yaw"]] = math.radians(clamped[12])
        self.data.ctrl[self._act_id["act_neck_pitch"]] = math.radians(clamped[13])

        wheel_rates = base_vel_to_wheel_rad_s(clamped[14], clamped[15], clamped[16])
        for act_name, omega in zip(MJCF_WHEEL_ACTUATORS, wheel_rates):
            self.data.ctrl[self._act_id[act_name]] = omega
        self._last_base_vel = (clamped[14], clamped[15], clamped[16])

        for _ in range(self.descriptor.substeps):
            self._mj.mj_step(self.model, self.data)
        self._step_idx += 1

        obs = self.get_observation()
        truncated = self._step_idx >= self.max_episode_steps
        info = {
            "backend": "mujoco",
            "mjcf_path": str(self.mjcf_path),
            "clamped_dims": clamped_count,
            "simulation": True,
        }
        return (obs, 0.0, False, truncated, info)

    def close(self) -> None:
        if self._renderer is not None and hasattr(self._renderer, "close"):
            self._renderer.close()
        self._renderer = None


class GenesisRwcEnv(RwcH1AEnvBackend):
    """Thin Genesis `v1.7+` MJCF wrapper preserving analytical inertias (`recompute_inertia=False`)."""

    @staticmethod
    def build_morph_kwargs(mjcf_path: str | Path) -> dict[str, Any]:
        """Return canonical `gs.morphs.MJCF` kwargs with explicit `recompute_inertia=False`."""
        return {
            "file": str(Path(mjcf_path)),
            "recompute_inertia": False,
        }

    def __init__(
        self,
        *,
        mjcf_path: str | Path | None = None,
        prefer_tabletop: bool = False,
        descriptor: RwcH1AEnvDescriptor | None = None,
        max_episode_steps: int = 400,
        backend: str = "cpu",
    ) -> None:
        try:
            import genesis as gs  # type: ignore[import-not-found]
        except ImportError as exc:
            raise ImportError(
                "GenesisRwcEnv requires optional dependency `genesis-world` (`pip install genesis-world`). "
                "Use `OfflineKinematicEnv` / `make_sim_robot('offline')` for zero-dependency runs."
            ) from exc

        self._gs = gs
        self.descriptor = descriptor or RwcH1AEnvDescriptor()
        self.max_episode_steps = max(1, int(max_episode_steps))
        self.mjcf_path = Path(mjcf_path) if mjcf_path is not None else resolve_mjcf_path(
            prefer_tabletop=prefer_tabletop
        )
        self.morph_kwargs = self.build_morph_kwargs(self.mjcf_path)

        gs_backend = getattr(gs, backend, gs.cpu)
        gs.init(backend=gs_backend)
        self.scene = gs.Scene(
            sim_options=gs.options.SimOptions(dt=1.0 / float(self.descriptor.sim_hz)),
            show_viewer=False,
        )
        self.robot = self.scene.add_entity(gs.morphs.MJCF(**self.morph_kwargs))
        self.scene.build()

        self._dof_idx = {
            name: self.robot.get_joint(name).dof_idx_local
            for name in (
                *MJCF_LEFT_ARM_JOINTS,
                *MJCF_RIGHT_ARM_JOINTS,
                *MJCF_NECK_JOINTS,
                *MJCF_FINGER_JOINTS,
            )
        }
        self._step_idx = 0
        self._last_base_vel = (0.0, 0.0, 0.0)
        self.reset()

    def reset(self, *, seed: int | None = None, pose: str = "ready") -> dict[str, Any]:
        del seed, pose
        self.scene.reset()
        self._step_idx = 0
        self._last_base_vel = (0.0, 0.0, 0.0)
        return self.get_observation()

    def get_observation(self) -> dict[str, Any]:
        qpos = self.robot.get_dofs_position()
        l_arm = [math.degrees(float(qpos[self._dof_idx[j]])) for j in MJCF_LEFT_ARM_JOINTS]
        r_arm = [math.degrees(float(qpos[self._dof_idx[j]])) for j in MJCF_RIGHT_ARM_JOINTS]
        neck = [math.degrees(float(qpos[self._dof_idx[j]])) for j in MJCF_NECK_JOINTS]
        l_w_mm = max(
            0.0,
            min(GRIPPER_WIDTH_LIMIT_MM[1], float(qpos[self._dof_idx["j_l_finger_a"]]) * 2000.0),
        )
        r_w_mm = max(
            0.0,
            min(GRIPPER_WIDTH_LIMIT_MM[1], float(qpos[self._dof_idx["j_r_finger_a"]]) * 2000.0),
        )
        l_tcp = arm_tcp_fk_mm(l_arm, "left")
        r_tcp = arm_tcp_fk_mm(r_arm, "right")
        state = (
            *l_arm,
            *r_arm,
            *l_tcp,
            *r_tcp,
            l_w_mm,
            0.0,
            r_w_mm,
            0.0,
            neck[0],
            neck[1],
            self._last_base_vel[0],
            self._last_base_vel[1],
            self._last_base_vel[2],
        )
        validate_observation(state)
        return {
            "observation.state": list(state),
            "step": self._step_idx,
            "t_s": round(self._step_idx / float(self.descriptor.control_hz), 6),
        }

    def step(
        self, action: Sequence[float]
    ) -> tuple[dict[str, Any], float, bool, bool, dict[str, Any]]:
        clamped, clamped_count = validate_action(action, clamp=True)
        target_dofs: list[int] = []
        target_vals: list[float] = []
        for i, jname in enumerate(MJCF_LEFT_ARM_JOINTS):
            target_dofs.append(self._dof_idx[jname])
            target_vals.append(math.radians(clamped[i]))
        for i, jname in enumerate(MJCF_RIGHT_ARM_JOINTS):
            target_dofs.append(self._dof_idx[jname])
            target_vals.append(math.radians(clamped[5 + i]))
        for jname, val_deg in zip(MJCF_NECK_JOINTS, (clamped[12], clamped[13])):
            target_dofs.append(self._dof_idx[jname])
            target_vals.append(math.radians(val_deg))
        for jname, width_mm in (
            ("j_l_finger_a", clamped[10]),
            ("j_l_finger_b", clamped[10]),
            ("j_r_finger_a", clamped[11]),
            ("j_r_finger_b", clamped[11]),
        ):
            target_dofs.append(self._dof_idx[jname])
            target_vals.append(width_mm * 0.0005)

        self.robot.control_dofs_position(target_vals, target_dofs)
        self._last_base_vel = (clamped[14], clamped[15], clamped[16])
        for _ in range(self.descriptor.substeps):
            self.scene.step()
        self._step_idx += 1

        obs = self.get_observation()
        truncated = self._step_idx >= self.max_episode_steps
        info = {
            "backend": "genesis",
            "mjcf_path": str(self.mjcf_path),
            "recompute_inertia": False,
            "clamped_dims": clamped_count,
            "simulation": True,
        }
        return (obs, 0.0, False, truncated, info)

    def close(self) -> None:
        return None


class LeRobotSimRobotAdapter:
    """Thin Hugging Face LeRobot `SimRobot`-compatible facade over any RWC-H1A backend."""

    robot_type = ROBOT_TYPE

    def __init__(self, backend: RwcH1AEnvBackend) -> None:
        self.backend = backend
        self.descriptor = backend.descriptor
        self.supports_command_hold = self.descriptor.supports_command_hold
        self.is_connected = False

    @property
    def observation_features(self) -> dict[str, Any]:
        feats: dict[str, Any] = {name: float for name in OBS_STATE_NAMES}
        if self.descriptor.include_image:
            feats[LEROBOT_IMAGE_KEY] = self.descriptor.camera_shape_hwc
        return feats

    @property
    def action_features(self) -> dict[str, type]:
        return {name: float for name in ACTION_NAMES}

    def connect(self, *, seed: int | None = None, pose: str = "ready") -> dict[str, Any]:
        obs = self.backend.reset(seed=seed, pose=pose)
        self.is_connected = True
        return self._format_obs(obs)

    def _require_connected(self) -> None:
        if not self.is_connected:
            raise RuntimeError("LeRobotSimRobotAdapter is not connected; call connect() first")

    def _format_obs(self, raw_obs: dict[str, Any]) -> dict[str, Any]:
        state = raw_obs["observation.state"]
        out: dict[str, Any] = {name: float(val) for name, val in zip(OBS_STATE_NAMES, state)}
        out["observation.state"] = list(state)
        if LEROBOT_IMAGE_KEY in raw_obs:
            out[LEROBOT_IMAGE_KEY] = raw_obs[LEROBOT_IMAGE_KEY]
        return out

    def get_observation(self) -> dict[str, Any]:
        self._require_connected()
        return self._format_obs(self.backend.get_observation())

    def send_action(
        self, action: Mapping[str, float] | Sequence[float]
    ) -> dict[str, float]:
        """Apply a named action dict or 17-D action sequence and return applied action dict."""
        self._require_connected()
        if isinstance(action, Mapping):
            missing = [name for name in ACTION_NAMES if name not in action]
            if missing:
                raise EnvValidationError(f"missing action keys: {missing[:4]}")
            vec: Sequence[float] = [action[name] for name in ACTION_NAMES]
        else:
            if len(action) != ACTION_DIM:
                raise EnvValidationError(f"expected {ACTION_DIM}-D action, got {len(action)}")
            vec = action

        _obs, _reward, _term, _trunc, info = self.backend.step(vec)
        applied = info.get("applied_action")
        if applied is None:
            applied_tuple, _ = validate_action(vec, clamp=True)
            applied = list(applied_tuple)
        return {name: float(val) for name, val in zip(ACTION_NAMES, applied)}

    def hold(self) -> dict[str, float]:
        """Command a safe zero-base-velocity hold at the current joint & gripper posture."""
        self._require_connected()
        return self.send_action(self.backend.hold_action())

    def disconnect(self) -> None:
        self.backend.close()
        self.is_connected = False


def make_sim_robot(
    backend: str = "offline",
    *,
    descriptor: RwcH1AEnvDescriptor | None = None,
    **kwargs: Any,
) -> LeRobotSimRobotAdapter:
    """Construct a `LeRobotSimRobotAdapter` backed by `'offline'`, `'mujoco'`, or `'genesis'`."""
    if backend == "offline":
        return LeRobotSimRobotAdapter(OfflineKinematicEnv(descriptor=descriptor, **kwargs))
    if backend == "mujoco":
        return LeRobotSimRobotAdapter(MuJoCoRwcEnv(descriptor=descriptor, **kwargs))
    if backend == "genesis":
        return LeRobotSimRobotAdapter(GenesisRwcEnv(descriptor=descriptor, **kwargs))
    raise ValueError(f"unknown backend {backend!r}; expected 'offline', 'mujoco', or 'genesis'")
