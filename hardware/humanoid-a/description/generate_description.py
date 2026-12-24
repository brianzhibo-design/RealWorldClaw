"""Single-source deterministic generator for RWC-H1A URDF and MuJoCo MJCF descriptions.

Pure Python standard library only. Reads canonical geometry, joint limits, actuator specs,
sensor poses, and design-stage mass budgets directly from the repository's existing sources:
  - software/humanoid-a/rwc_h1a/{kin.py,safety.py,guard.py,sim/world.py}
  - software/humanoid-a/manifests/{arm-h1a,head-h1a,base-h1a,hand-p1}.json
  - hardware/humanoid-a/calc/{calc-results.json,sense_a.py}
  - software/rust-pilot/crates/rwc-core/src/scene.rs

Outputs (SI units: m, rad, kg, N*m, rad/s; Robot Frame: +X right, +Y forward, +Z up):
  - hardware/humanoid-a/description/rwc_h1a.urdf         (URDF 1.0 robot description)
  - hardware/humanoid-a/description/rwc_h1a.xml          (pure Menagerie-compliant robot MJCF; zero lights/floor/scene)
  - hardware/humanoid-a/description/scene.xml            (Menagerie studio scene including rwc_h1a.xml + robot keyframes)
  - hardware/humanoid-a/description/scene_tabletop.xml   (tabletop manipulation scene including rwc_h1a.xml + cubes)

Design-stage computed model: never printed, weighed, or verified on physical hardware.
Actuator gains (kp/kv) and friction defaults are design-stage simulation values (not empirically
identified on physical hardware); stall torques follow calc/sense_a.py & manifests/*.json.
Usage:
  python3 -B hardware/humanoid-a/description/generate_description.py
  python3 -B hardware/humanoid-a/description/generate_description.py --check
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import sys
from pathlib import Path
from xml.etree import ElementTree as ET

sys.dont_write_bytecode = True

DESC_DIR = Path(__file__).resolve().parent
REPO_ROOT = DESC_DIR.parents[2]
SW_ROOT = REPO_ROOT / "software" / "humanoid-a"
if str(SW_ROOT) not in sys.path:
    sys.path.insert(0, str(SW_ROOT))

from rwc_h1a import guard as rwc_guard  # noqa: E402
from rwc_h1a import kin as rwc_kin  # noqa: E402
from rwc_h1a import safety as rwc_safety  # noqa: E402
from rwc_h1a.sim import world as rwc_world  # noqa: E402

MM = 1e-3
DEG = math.pi / 180.0
G_KG = 1e-3


# ------------------------------------------------------------------ Math & Inertia Helpers
def _fmt(v: float, nd: int = 6) -> str:
    if abs(v) < 5e-10:
        v = 0.0
    s = f"{v:.{nd}f}"
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return "0" if s == "-0" else s


def _fmt_vec(vals, nd: int = 6) -> str:
    return " ".join(_fmt(float(v), nd) for v in vals)


def _box_inertia(mass: float, sx: float, sy: float, sz: float) -> tuple[float, float, float]:
    """Principal moments of inertia (kg*m^2) of a solid box (full lengths sx, sy, sz)."""
    k = mass / 12.0
    return (k * (sy * sy + sz * sz), k * (sx * sx + sz * sz), k * (sx * sx + sy * sy))


def _cyl_inertia(mass: float, r: float, h: float) -> tuple[float, float, float]:
    """Principal moments of inertia (kg*m^2) of a solid cylinder along Z (radius r, length h)."""
    ixx = mass * (3.0 * r * r + h * h) / 12.0
    izz = 0.5 * mass * r * r
    return (ixx, ixx, izz)


def _sphere_inertia(mass: float, r: float) -> tuple[float, float, float]:
    val = 0.4 * mass * r * r
    return (val, val, val)


def _cross(a: tuple[float, float, float], b: tuple[float, float, float]) -> tuple[float, float, float]:
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _norm(v: tuple[float, float, float]) -> tuple[float, float, float]:
    n = math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])
    return (v[0] / n, v[1] / n, v[2] / n)


def _rot_to_rpy(R: list[list[float]]) -> tuple[float, float, float]:
    """Convert 3x3 rotation matrix R = Rz(yaw) Ry(pitch) Rx(roll) to URDF (roll, pitch, yaw)."""
    sy = max(-1.0, min(1.0, -R[2][0]))
    pitch = math.asin(sy)
    if abs(abs(sy) - 1.0) < 1e-9:
        roll = 0.0
        yaw = math.atan2(-R[0][1], R[1][1])
    else:
        roll = math.atan2(R[2][1], R[2][2])
        yaw = math.atan2(R[1][0], R[0][0])
    return (roll, pitch, yaw)


def _rot_to_quat(R: list[list[float]]) -> tuple[float, float, float, float]:
    """Convert 3x3 rotation matrix to MuJoCo quaternion (w, x, y, z) with w >= 0."""
    tr = R[0][0] + R[1][1] + R[2][2]
    if tr > 0.0:
        s = math.sqrt(tr + 1.0) * 2.0
        w = 0.25 * s
        x = (R[2][1] - R[1][2]) / s
        y = (R[0][2] - R[2][0]) / s
        z = (R[1][0] - R[0][1]) / s
    elif R[0][0] > R[1][1] and R[0][0] > R[2][2]:
        s = math.sqrt(1.0 + R[0][0] - R[1][1] - R[2][2]) * 2.0
        w = (R[2][1] - R[1][2]) / s
        x = 0.25 * s
        y = (R[0][1] + R[1][0]) / s
        z = (R[0][2] + R[2][0]) / s
    elif R[1][1] > R[2][2]:
        s = math.sqrt(1.0 + R[1][1] - R[0][0] - R[2][2]) * 2.0
        w = (R[0][2] - R[2][0]) / s
        x = (R[0][1] + R[1][0]) / s
        y = 0.25 * s
        z = (R[1][2] + R[2][1]) / s
    else:
        s = math.sqrt(1.0 + R[2][2] - R[0][0] - R[1][1]) * 2.0
        w = (R[1][0] - R[0][1]) / s
        x = (R[0][2] + R[2][0]) / s
        y = (R[1][2] + R[2][1]) / s
        z = 0.25 * s
    if w < 0.0:
        w, x, y, z = -w, -x, -y, -z
    n = math.sqrt(w * w + x * x + y * y + z * z)
    return (w / n, x / n, y / n, z / n)


def _basis_from_z_and_x(z_dir: tuple[float, float, float], x_hint: tuple[float, float, float]) -> list[list[float]]:
    """Build right-handed 3x3 rotation matrix with column 2 = +z_dir and column 0 aligned to x_hint."""
    z = _norm(z_dir)
    x = _norm(x_hint)
    y = _norm(_cross(z, x))
    x = _norm(_cross(y, z))
    return [
        [x[0], y[0], z[0]],
        [x[1], y[1], z[1]],
        [x[2], y[2], z[2]],
    ]


# ------------------------------------------------------------------ Source Extraction
def _parse_sense_a(path: Path) -> dict:
    """Extract canonical sensor & actuator parameters from calc/sense_a.py without importing numpy."""
    txt = path.read_text(encoding="utf-8")
    m_sens = re.search(
        r"SENSOR_Z,\s*SENSOR_TILT,\s*SENSOR_U,\s*SENSOR_V,\s*SENSOR_FOV\s*=\s*"
        r"([0-9.]+),\s*([0-9.]+),\s*([0-9.]+),\s*([0-9.]+),\s*([0-9.]+)",
        txt,
    )
    if not m_sens:
        raise RuntimeError("Could not parse SENSOR_* constants from sense_a.py")
    m_stall = re.search(r'STALL\s*=\s*\{"S1":\s*([0-9.]+),\s*"其他":\s*([0-9.]+)\}', txt)
    m_fric = re.search(r"FRIC\s*=\s*([0-9.]+)", txt)
    m_rotor = re.search(r"ROTOR\s*=\s*([0-9.]+)", txt)
    m_collar = re.search(
        r"for n, z, el in \(\((\d+),\s*([0-9.]+),\s*([-0-9.]+)\),\s*\((\d+),\s*([0-9.]+),\s*([-0-9.]+)\)\)",
        txt,
    )
    m_collar_r = re.search(r"\[(\d+)\s*\*\s*math\.cos\(a\),\s*(\d+)\s*\*\s*math\.sin\(a\),\s*z\]", txt)
    if not (m_stall and m_fric and m_rotor and m_collar and m_collar_r):
        raise RuntimeError("Could not parse actuator/collar constants from sense_a.py")
    return {
        "sensor_z_mm": float(m_sens.group(1)),
        "sensor_tilt_deg": float(m_sens.group(2)),
        "sensor_u_mm": float(m_sens.group(3)),
        "sensor_v_mm": float(m_sens.group(4)),
        "sensor_fov_deg": float(m_sens.group(5)),
        "stall_s1_nm": float(m_stall.group(1)),
        "stall_other_nm": float(m_stall.group(2)),
        "fric_nm": float(m_fric.group(1)),
        "rotor_kgm2": float(m_rotor.group(1)),
        "collar_r_mm": float(m_collar_r.group(1)),
        "collar_rings": [
            (int(m_collar.group(1)), float(m_collar.group(2)), float(m_collar.group(3))),
            (int(m_collar.group(4)), float(m_collar.group(5)), float(m_collar.group(6))),
        ],
    }


def _parse_scene_rs(path: Path) -> dict:
    """Extract canonical tabletop & cube dimensions from software/rust-pilot/crates/rwc-core/src/scene.rs."""
    txt = path.read_text(encoding="utf-8")

    def _f(name: str) -> float:
        m = re.search(rf"\b{name}:\s*([-0-9.]+)", txt)
        if not m:
            raise RuntimeError(f"Could not parse {name} from scene.rs")
        return float(m.group(1))

    m_cube = re.search(r"CUBE_SIZE_MM:\s*f64\s*=\s*([0-9.]+)", txt)
    m_vfov = re.search(r"CAM_VFOV_DEG:\s*f64\s*=\s*([0-9.]+)", txt)
    if not (m_cube and m_vfov):
        raise RuntimeError("Could not parse CUBE_SIZE_MM / CAM_VFOV_DEG from scene.rs")
    table_z = _f("z_mm")
    cube_mm = float(m_cube.group(1))

    blocks = []
    for m in re.finditer(
        r'id:\s*"([^"]+)"[^}]*?pos_mm:\s*\[([0-9.-]+),\s*([0-9.-]+),\s*rest_z\][^}]*?mass_g:\s*([0-9.]+)',
        txt,
        re.S,
    ):
        blocks.append({
            "id": m.group(1),
            "pos_mm": (float(m.group(2)), float(m.group(3)), table_z + 0.5 * cube_mm),
            "size_mm": cube_mm,
            "mass_g": float(m.group(4)),
        })
    if len(blocks) != 3:
        raise RuntimeError(f"Expected 3 scene blocks in scene.rs, got {len(blocks)}")

    return {
        "table": {
            "x_min_mm": _f("x_min_mm"),
            "x_max_mm": _f("x_max_mm"),
            "y_min_mm": _f("y_min_mm"),
            "y_max_mm": _f("y_max_mm"),
            "z_mm": table_z,
        },
        "bin": {
            "x_min_mm": 252.0,
            "x_max_mm": 348.0,
            "y_min_mm": 292.0,
            "y_max_mm": 382.0,
            "floor_z_mm": _f("floor_z_mm"),
            "wall_height_mm": _f("wall_height_mm"),
            "wall_thickness_mm": _f("wall_thickness_mm"),
        },
        "blocks": blocks,
        "cam_vfov_deg": float(m_vfov.group(1)),
    }


def _manifest_limit(manifest: dict, limit_id: str) -> tuple[float | None, float | None]:
    for item in manifest["limits"]:
        if item["id"] == limit_id:
            return (item.get("min"), item.get("max"))
    raise KeyError(limit_id)


def load_spec() -> dict:
    """Assemble the unified single-source H1A robot specification from repo ground truth."""
    calc = json.loads((REPO_ROOT / "hardware/humanoid-a/calc/calc-results.json").read_text(encoding="utf-8"))
    arm_m = json.loads((SW_ROOT / "manifests/arm-h1a.json").read_text(encoding="utf-8"))
    head_m = json.loads((SW_ROOT / "manifests/head-h1a.json").read_text(encoding="utf-8"))
    base_m = json.loads((SW_ROOT / "manifests/base-h1a.json").read_text(encoding="utf-8"))
    hand_m = json.loads((SW_ROOT / "manifests/hand-p1.json").read_text(encoding="utf-8"))
    sense = _parse_sense_a(REPO_ROOT / "hardware/humanoid-a/calc/sense_a.py")
    scene = _parse_scene_rs(REPO_ROOT / "software/rust-pilot/crates/rwc-core/src/scene.rs")

    # Mass budget directly from calc-results.json (rest pose: 10,042 g total)
    mod_g = calc["poses"]["rest"]["by_module_g"]
    total_mass_g = int(calc["poses"]["rest"]["mass_g"])
    arm_total_g = int(mod_g["arm_r"])             # 1325 g per arm (incl. hand-p1 275 g)
    arm_moving_g = int(calc["arm_joints"]["cases"]["reach"]["arm_moving_g"])         # 1316 g
    forearm_moving_g = int(calc["arm_joints"]["cases"]["reach"]["forearm_moving_g"])  # 1054 g
    hand_p1_g = int(hand_m["x_tool"]["mass_g"])   # 275 g
    finger_g = 25                                 # 25 g per jaw (A/B)
    hand_base_g = hand_p1_g - 2 * finger_g        # 225 g
    shoulder_link_g = arm_total_g - arm_moving_g  # 9 g (S1/S2 bracket)
    upper_arm_g = arm_moving_g - forearm_moving_g  # 262 g
    forearm_wrist_g = forearm_moving_g - hand_p1_g  # 779 g split across forearm + wrist pitch/roll
    forearm_g = 420
    wrist_pitch_g = 180
    wrist_roll_g = forearm_wrist_g - forearm_g - wrist_pitch_g  # 179 g
    assert shoulder_link_g + upper_arm_g + forearm_g + wrist_pitch_g + wrist_roll_g + hand_p1_g == arm_total_g

    head_total_g = int(mod_g["head"])             # 764 g
    head_pitch_g = int(calc["head_pitch"]["mass_g"])  # 491 g
    neck_yaw_g = head_total_g - head_pitch_g      # 273 g

    base_total_g = int(mod_g["base"])             # 3630 g
    wheel_each_g = 150                            # 150 g per Φ100 omni wheel (4 * 150 = 600 g)
    base_body_g = base_total_g - 4 * wheel_each_g  # 3030 g

    # Remainder (torso + upper + shared fasteners/cables + 1 g rounding residual) -> torso_link
    torso_g = total_mass_g - base_total_g - head_total_g - 2 * arm_total_g  # 2998 g

    # Kinematic dimensions (m)
    sx, sy, sz = (v * MM for v in rwc_kin.SHOULDER)
    l_upper = rwc_kin.L_UPPER * MM
    l_fore = rwc_kin.L_FORE * MM
    l_wrist = rwc_kin.L_WRIST * MM
    neck_yaw_z = 0.720
    head_pitch_z = rwc_kin.HEAD_PITCH_Z * MM
    neck_pitch_dz = head_pitch_z - neck_yaw_z     # 0.065 m
    head_cam = tuple(v * MM for v in rwc_kin.HEAD_CAM)
    base_r = rwc_kin.BASE_R * MM
    wheel_r = rwc_kin.WHEEL_R * MM
    wheel_w = 0.040                               # Nominal 40 mm envelope per calc-report.md
    tcp_hard_z = hand_m["x_tool"]["tcp_by_kit"]["hard"][2] * MM
    tcp_finray_z = hand_m["x_tool"]["tcp_by_kit"]["finray"][2] * MM
    open_max = _manifest_limit(hand_m, "width_range")[1] * MM  # 0.056 m

    # Calibrate torso COM inside torso physical box [-0.114..0.114, -0.101..0.074, 0.360..0.671]
    # so assembled rest-pose COM matches calc-results.json poses.rest.cog_mm = [0.2, 4.3, 375.3] mm.
    base_com = (0.0, 0.0, 0.095)
    neck_yaw_com = (0.0, 0.0, 0.032)
    head_com = (
        0.0,
        calc["head_pitch"]["cog_from_axis_mm"]["forward_y"] * MM,
        calc["head_pitch"]["cog_from_axis_mm"]["up_z"] * MM,
    )

    # Local link COMs in arm links (arm hangs along -Z at zero pose)
    arm_link_coms = {
        "shoulder": (0.0, 0.0, 0.0),
        "upper": (0.0, 0.0, -0.5 * l_upper),
        "fore": (0.0, 0.0, -0.5 * l_fore),
        "wrist_pitch": (0.0, 0.0, -0.5 * l_wrist),
        "wrist_roll": (0.0, 0.0, 0.0),
        "hand_base": (0.0, 0.0, 0.045),          # in wrist_port frame (+Z along fingers)
        "finger_a": (0.014, 0.0, 0.090),
        "finger_b": (-0.014, 0.0, 0.090),
    }

    # Compute exact rest-pose moment sum of every non-torso link
    rest_q = rwc_kin.POSES["rest"]
    mx = my = mz = 0.0
    mx += (base_body_g * G_KG) * base_com[0]
    my += (base_body_g * G_KG) * base_com[1]
    mz += (base_body_g * G_KG) * base_com[2]
    for phi_deg in rwc_kin.WHEEL_PHI:
        rad = phi_deg * DEG
        mx += (wheel_each_g * G_KG) * (base_r * math.cos(rad))
        my += (wheel_each_g * G_KG) * (base_r * math.sin(rad))
        mz += (wheel_each_g * G_KG) * wheel_r
    mx += (neck_yaw_g * G_KG) * neck_yaw_com[0]
    my += (neck_yaw_g * G_KG) * neck_yaw_com[1]
    mz += (neck_yaw_g * G_KG) * (neck_yaw_z + neck_yaw_com[2])
    mx += (head_pitch_g * G_KG) * head_com[0]
    my += (head_pitch_g * G_KG) * head_com[1]
    mz += (head_pitch_g * G_KG) * (head_pitch_z + head_com[2])

    for side in ("right", "left"):
        ch = rwc_kin.arm_chain(rest_q, side, 0.0)
        sh = tuple(v * MM for v in ch["shoulder"])
        el = tuple(v * MM for v in ch["elbow"])
        wr = tuple(v * MM for v in ch["wrist"])
        pt = tuple(v * MM for v in ch["port"])
        tz = ch["tool_z"]
        mid_up = tuple(0.5 * (a + b) for a, b in zip(sh, el))
        mid_fo = tuple(0.5 * (a + b) for a, b in zip(el, wr))
        mid_wr = tuple(0.5 * (a + b) for a, b in zip(wr, pt))
        hand_c = tuple(pt[i] + tz[i] * 0.045 for i in range(3))
        fing_c = tuple(pt[i] + tz[i] * 0.090 for i in range(3))
        for m_g, pos in (
            (shoulder_link_g, sh),
            (upper_arm_g, mid_up),
            (forearm_g, mid_fo),
            (wrist_pitch_g, mid_wr),
            (wrist_roll_g, pt),
            (hand_base_g, hand_c),
            (2 * finger_g, fing_c),
        ):
            mx += (m_g * G_KG) * pos[0]
            my += (m_g * G_KG) * pos[1]
            mz += (m_g * G_KG) * pos[2]

    tgt_cog = tuple(v * MM for v in calc["poses"]["rest"]["cog_mm"])
    torso_m = torso_g * G_KG
    torso_com = (
        (total_mass_g * G_KG * tgt_cog[0] - mx) / torso_m,
        (total_mass_g * G_KG * tgt_cog[1] - my) / torso_m,
        (total_mass_g * G_KG * tgt_cog[2] - mz) / torso_m,
    )
    # Sanity-check calibrated torso COM lies strictly inside torso keep-out box
    t_lo, t_hi = rwc_kin.KEEP_OUT_BOXES["torso"]
    for i in range(3):
        if not (t_lo[i] * MM <= torso_com[i] <= t_hi[i] * MM):
            raise RuntimeError(f"Calibrated torso COM axis {i}={torso_com[i]:.4f} outside torso box")

    # Joint limits (rad) from manifests (checked against kin.py)
    arm_limits_deg = [tuple(_manifest_limit(arm_m, f"{j}_range")) for j in rwc_kin.JOINTS]
    for j, lim in zip(rwc_kin.JOINTS, arm_limits_deg):
        assert lim == rwc_kin.ARM_LIMITS[j], f"Manifest vs kin.py mismatch on {j}"
    neck_yaw_lim_deg = tuple(_manifest_limit(head_m, "yaw_range"))
    neck_pitch_lim_deg = tuple(_manifest_limit(head_m, "pitch_range"))

    # Actuator limits
    arm_vel_s14_rads = rwc_safety.AGENT["arm_speed_default"] * DEG   # 24 deg/s
    arm_vel_s5_rads = rwc_safety.AGENT["arm_roll_speed"] * DEG       # 45 deg/s
    neck_vel_rads = rwc_safety.AGENT["head_speed"] * DEG             # 90 deg/s
    wheel_vel_rads = 45.0 / 60.0 * 2.0 * math.pi                     # 45 rpm no-load ST3215
    grip_force_max = _manifest_limit(hand_m, "force_max")[1]         # 20.0 N
    grip_vel_half_ms = 0.5 * _manifest_limit(hand_m, "speed_max")[1] * MM  # 0.020 m/s per finger

    # Collar ToF sensors (12 total: 8 low @ -20 deg + 4 high @ +52 deg)
    collar_sensors = []
    r_col = sense["collar_r_mm"] * MM
    for ring_idx, (count, z_mm, el_deg) in enumerate(sense["collar_rings"]):
        tag = "low" if ring_idx == 0 else "high"
        el = el_deg * DEG
        for k in range(count):
            az = 2.0 * math.pi * k / count
            pos = (r_col * math.cos(az), r_col * math.sin(az), z_mm * MM)
            z_dir = (math.cos(el) * math.cos(az), math.cos(el) * math.sin(az), math.sin(el))
            x_hint = (math.sin(az), -math.cos(az), 0.0)
            rot = _basis_from_z_and_x(z_dir, x_hint)
            collar_sensors.append({
                "name": f"tof_collar_{tag}_{k}",
                "pos": pos,
                "rpy": _rot_to_rpy(rot),
                "quat": _rot_to_quat(rot),
                "az_deg": round(360.0 * k / count, 3),
                "el_deg": el_deg,
            })

    # Edge cliff ToF sensors (8 total: 2 per wheel pod @ HOOD_DEG = 45, 135, 225, 315)
    edge_sensors = []
    pod_names = ("fr", "fl", "rl", "rr")
    su = sense["sensor_u_mm"] * MM
    sv = sense["sensor_v_mm"] * MM
    sz_e = sense["sensor_z_mm"] * MM
    tilt = sense["sensor_tilt_deg"] * DEG
    idx = 0
    for pod, deg in zip(pod_names, rwc_guard.HOOD_DEG):
        a = deg * DEG
        ca, sa = math.cos(a), math.sin(a)
        z_dir = (math.sin(tilt) * ca, math.sin(tilt) * sa, -math.cos(tilt))
        x_hint = (-sa, ca, 0.0)
        rot = _basis_from_z_and_x(z_dir, x_hint)
        for sub_name, sign_v in (("a", -1.0), ("b", 1.0)):
            v = sign_v * sv
            pos = (su * ca - v * sa, su * sa + v * ca, sz_e)
            edge_sensors.append({
                "name": f"tof_edge_{idx}_{pod}_{sub_name}",
                "pos": pos,
                "rpy": _rot_to_rpy(rot),
                "quat": _rot_to_quat(rot),
                "hood_deg": deg,
                "tilt_deg": sense["sensor_tilt_deg"],
            })
            idx += 1

    return {
        "total_mass_kg": total_mass_g * G_KG,
        "rest_cog_m": tgt_cog,
        "dims": calc["dims"],
        "masses_kg": {
            "base": base_body_g * G_KG,
            "wheel": wheel_each_g * G_KG,
            "torso": torso_m,
            "neck_yaw": neck_yaw_g * G_KG,
            "head": head_pitch_g * G_KG,
            "shoulder": shoulder_link_g * G_KG,
            "upper": upper_arm_g * G_KG,
            "fore": forearm_g * G_KG,
            "wrist_pitch": wrist_pitch_g * G_KG,
            "wrist_roll": wrist_roll_g * G_KG,
            "hand_base": hand_base_g * G_KG,
            "finger": finger_g * G_KG,
        },
        "coms_m": {
            "base": base_com,
            "torso": torso_com,
            "neck_yaw": neck_yaw_com,
            "head": head_com,
            "arm": arm_link_coms,
        },
        "geom": {
            "shoulder": (sx, sy, sz),
            "l_upper": l_upper,
            "l_fore": l_fore,
            "l_wrist": l_wrist,
            "neck_yaw_z": neck_yaw_z,
            "neck_pitch_dz": neck_pitch_dz,
            "head_pitch_z": head_pitch_z,
            "head_cam": head_cam,
            "base_r": base_r,
            "wheel_r": wheel_r,
            "wheel_w": wheel_w,
            "wheel_phi_deg": tuple(rwc_kin.WHEEL_PHI),
            "tcp_hard_z": tcp_hard_z,
            "tcp_finray_z": tcp_finray_z,
            "open_max": open_max,
            "bumper_axis": rwc_world.AXIS * MM,
            "bumper_diag": rwc_world.DIAG * MM,
            "torso_box_lo": tuple(v * MM for v in t_lo),
            "torso_box_hi": tuple(v * MM for v in t_hi),
            "head_radius": 0.101,
            "link_radius": {k: v * MM for k, v in rwc_kin.LINK_RADIUS.items()},
        },
        "limits": {
            "arm_deg": arm_limits_deg,
            "neck_yaw_deg": neck_yaw_lim_deg,
            "neck_pitch_deg": neck_pitch_lim_deg,
            "arm_vel_s14_rads": arm_vel_s14_rads,
            "arm_vel_s5_rads": arm_vel_s5_rads,
            "neck_vel_rads": neck_vel_rads,
            "wheel_vel_rads": wheel_vel_rads,
            "grip_force_max": grip_force_max,
            "grip_vel_half_ms": grip_vel_half_ms,
            "base_speed_max_ms": _manifest_limit(base_m, "speed_max")[1] * MM,
            "stall_s1_nm": sense["stall_s1_nm"],
            "stall_other_nm": sense["stall_other_nm"],
            "fric_nm": sense["fric_nm"],
            "rotor_kgm2": sense["rotor_kgm2"],
        },
        "sensors": {
            "collar": collar_sensors,
            "edge": edge_sensors,
            "imu_pos": (0.0, 0.0, 0.140),
        },
        "scene": scene,
        "poses_deg": dict(rwc_kin.POSES),
    }


# ------------------------------------------------------------------ URDF Builder
def _add_inertial(parent: ET.Element, mass: float, xyz: tuple[float, float, float], diag: tuple[float, float, float]) -> None:
    ine = ET.SubElement(parent, "inertial")
    ET.SubElement(ine, "origin", xyz=_fmt_vec(xyz), rpy="0 0 0")
    ET.SubElement(ine, "mass", value=_fmt(mass))
    ET.SubElement(
        ine,
        "inertia",
        ixx=_fmt(diag[0], 8),
        ixy="0",
        ixz="0",
        iyy=_fmt(diag[1], 8),
        iyz="0",
        izz=_fmt(diag[2], 8),
    )


def _add_geom_box(parent: ET.Element, tag: str, xyz, rpy, size, mat: str | None = None) -> None:
    el = ET.SubElement(parent, tag)
    ET.SubElement(el, "origin", xyz=_fmt_vec(xyz), rpy=_fmt_vec(rpy))
    g = ET.SubElement(el, "geometry")
    ET.SubElement(g, "box", size=_fmt_vec(size))
    if mat and tag == "visual":
        ET.SubElement(el, "material", name=mat)


def _add_geom_cyl(parent: ET.Element, tag: str, xyz, rpy, radius: float, length: float, mat: str | None = None) -> None:
    el = ET.SubElement(parent, tag)
    ET.SubElement(el, "origin", xyz=_fmt_vec(xyz), rpy=_fmt_vec(rpy))
    g = ET.SubElement(el, "geometry")
    ET.SubElement(g, "cylinder", radius=_fmt(radius), length=_fmt(length))
    if mat and tag == "visual":
        ET.SubElement(el, "material", name=mat)


def _add_geom_sphere(parent: ET.Element, tag: str, xyz, radius: float, mat: str | None = None) -> None:
    el = ET.SubElement(parent, tag)
    ET.SubElement(el, "origin", xyz=_fmt_vec(xyz), rpy="0 0 0")
    g = ET.SubElement(el, "geometry")
    ET.SubElement(g, "sphere", radius=_fmt(radius))
    if mat and tag == "visual":
        ET.SubElement(el, "material", name=mat)


def _add_fixed_frame(robot: ET.Element, parent: str, child: str, xyz, rpy=(0.0, 0.0, 0.0)) -> None:
    ET.SubElement(robot, "link", name=child)
    j = ET.SubElement(robot, "joint", name=f"j_{child}", type="fixed")
    ET.SubElement(j, "parent", link=parent)
    ET.SubElement(j, "child", link=child)
    ET.SubElement(j, "origin", xyz=_fmt_vec(xyz), rpy=_fmt_vec(rpy))


def build_urdf(spec: dict) -> str:
    """Build deterministic URDF 1.0 XML string for RWC-H1A."""
    robot = ET.Element("robot", name="rwc_h1a")
    robot.append(
        ET.Comment(
            " RealWorldClaw RWC-H1A URDF (single-source generated by generate_description.py). "
            "Robot frame: +X right, +Y forward, +Z up, origin on floor below base center. "
            "Design-stage computed model (10.042 kg, unprinted / untested on physical hardware). "
            "Shoulder s1 limits [-20, +120] deg follow software/manifest canonical values "
            "(STATUS-001 open item #1: cables.csv still assumes [-45, +180] deg). "
        )
    )

    # Materials
    for name, rgba in (
        ("rwc_white", "0.90 0.91 0.93 1.0"),
        ("rwc_slate", "0.26 0.30 0.35 1.0"),
        ("rwc_accent", "0.14 0.45 0.78 1.0"),
        ("rwc_rubber", "0.15 0.16 0.18 1.0"),
        ("rwc_visor", "0.08 0.12 0.18 0.85"),
    ):
        m = ET.SubElement(robot, "material", name=name)
        ET.SubElement(m, "color", rgba=rgba)

    g = spec["geom"]
    ms = spec["masses_kg"]
    coms = spec["coms_m"]
    lim = spec["limits"]

    # Root footprint + base_link
    ET.SubElement(robot, "link", name="base_footprint")
    base = ET.SubElement(robot, "link", name="base_link")
    _add_inertial(base, ms["base"], coms["base"], _cyl_inertia(ms["base"], 0.205, 0.160))
    # Main chassis + lower bumper cylinder + spine column
    for tag in ("visual", "collision"):
        _add_geom_cyl(base, tag, (0.0, 0.0, 0.090), (0.0, 0.0, 0.0), 0.195, 0.120, "rwc_slate")
        _add_geom_cyl(base, tag, (0.0, 0.0, 0.185), (0.0, 0.0, 0.0), 0.115, 0.070, "rwc_white")
        _add_geom_cyl(base, tag, (0.0, 0.0, 0.300), (0.0, 0.0, 0.0), 0.033, 0.160, "rwc_slate")
    j_fp = ET.SubElement(robot, "joint", name="j_base_footprint", type="fixed")
    ET.SubElement(j_fp, "parent", link="base_footprint")
    ET.SubElement(j_fp, "child", link="base_link")
    ET.SubElement(j_fp, "origin", xyz="0 0 0", rpy="0 0 0")

    # 4 X-omni wheels (FR 45, FL 135, RL 225, RR 315 deg)
    wheel_names = ("wheel_fr", "wheel_fl", "wheel_rl", "wheel_rr")
    w_iner = _cyl_inertia(ms["wheel"], g["wheel_r"], g["wheel_w"])
    for wname, phi_deg in zip(wheel_names, g["wheel_phi_deg"]):
        phi = phi_deg * DEG
        ca, sa = math.cos(phi), math.sin(phi)
        # Rotate cylinder Z axis to radial outward vector (ca, sa, 0)
        rot_w = _basis_from_z_and_x((ca, sa, 0.0), (-sa, ca, 0.0))
        rpy_w = _rot_to_rpy(rot_w)
        wl = ET.SubElement(robot, "link", name=wname)
        _add_inertial(wl, ms["wheel"], (0.0, 0.0, 0.0), w_iner)
        for tag in ("visual", "collision"):
            _add_geom_cyl(wl, tag, (0.0, 0.0, 0.0), (0.0, 0.0, 0.0), g["wheel_r"], g["wheel_w"], "rwc_rubber")
        jw = ET.SubElement(robot, "joint", name=f"j_{wname}", type="continuous")
        ET.SubElement(jw, "parent", link="base_link")
        ET.SubElement(jw, "child", link=wname)
        ET.SubElement(
            jw,
            "origin",
            xyz=_fmt_vec((g["base_r"] * ca, g["base_r"] * sa, g["wheel_r"])),
            rpy=_fmt_vec(rpy_w),
        )
        ET.SubElement(jw, "axis", xyz="0 0 1")
        ET.SubElement(
            jw,
            "limit",
            effort=_fmt(lim["stall_other_nm"]),
            velocity=_fmt(lim["wheel_vel_rads"]),
        )
        ET.SubElement(jw, "dynamics", damping="0.05", friction=_fmt(lim["fric_nm"]))

    # Base IMU & 20 Guard ToF sensor frames
    _add_fixed_frame(robot, "base_link", "imu_link", spec["sensors"]["imu_pos"])
    for s in spec["sensors"]["collar"]:
        _add_fixed_frame(robot, "base_link", s["name"], s["pos"], s["rpy"])
    for s in spec["sensors"]["edge"]:
        _add_fixed_frame(robot, "base_link", s["name"], s["pos"], s["rpy"])

    # Torso link (matches KEEP_OUT_BOXES["torso"])
    t_lo, t_hi = g["torso_box_lo"], g["torso_box_hi"]
    t_size = tuple(hi - lo for lo, hi in zip(t_lo, t_hi))
    t_mid = tuple(0.5 * (lo + hi) for lo, hi in zip(t_lo, t_hi))
    torso = ET.SubElement(robot, "link", name="torso_link")
    _add_inertial(torso, ms["torso"], coms["torso"], _box_inertia(ms["torso"], *t_size))
    for tag in ("visual", "collision"):
        _add_geom_box(torso, tag, t_mid, (0.0, 0.0, 0.0), t_size, "rwc_white")
    j_torso = ET.SubElement(robot, "joint", name="j_torso", type="fixed")
    ET.SubElement(j_torso, "parent", link="base_link")
    ET.SubElement(j_torso, "child", link="torso_link")
    ET.SubElement(j_torso, "origin", xyz="0 0 0", rpy="0 0 0")

    # 2-DOF Neck + Head + Camera + Display
    neck_yaw = ET.SubElement(robot, "link", name="neck_yaw_link")
    _add_inertial(neck_yaw, ms["neck_yaw"], coms["neck_yaw"], _cyl_inertia(ms["neck_yaw"], 0.036, 0.065))
    for tag in ("visual", "collision"):
        _add_geom_cyl(neck_yaw, tag, (0.0, 0.0, 0.032), (0.0, 0.0, 0.0), 0.036, 0.065, "rwc_slate")
    j_ny = ET.SubElement(robot, "joint", name="j_neck_yaw", type="revolute")
    ET.SubElement(j_ny, "parent", link="torso_link")
    ET.SubElement(j_ny, "child", link="neck_yaw_link")
    ET.SubElement(j_ny, "origin", xyz=_fmt_vec((0.0, 0.0, g["neck_yaw_z"])), rpy="0 0 0")
    ET.SubElement(j_ny, "axis", xyz="0 0 1")
    ET.SubElement(
        j_ny,
        "limit",
        lower=_fmt(lim["neck_yaw_deg"][0] * DEG),
        upper=_fmt(lim["neck_yaw_deg"][1] * DEG),
        effort=_fmt(lim["stall_other_nm"]),
        velocity=_fmt(lim["neck_vel_rads"]),
    )
    ET.SubElement(j_ny, "dynamics", damping="0.05", friction=_fmt(lim["fric_nm"]))

    head = ET.SubElement(robot, "link", name="head_link")
    _add_inertial(head, ms["head"], coms["head"], _sphere_inertia(ms["head"], 0.085))
    for tag in ("visual", "collision"):
        _add_geom_box(head, tag, (0.0, 0.0, 0.0), (0.0, 0.0, 0.0), (0.165, 0.130, 0.122), "rwc_white")
    _add_geom_box(head, "visual", (0.0, 0.066, 0.0), (0.0, 0.0, 0.0), (0.135, 0.006, 0.082), "rwc_visor")
    j_np = ET.SubElement(robot, "joint", name="j_neck_pitch", type="revolute")
    ET.SubElement(j_np, "parent", link="neck_yaw_link")
    ET.SubElement(j_np, "child", link="head_link")
    ET.SubElement(j_np, "origin", xyz=_fmt_vec((0.0, 0.0, g["neck_pitch_dz"])), rpy="0 0 0")
    ET.SubElement(j_np, "axis", xyz="1 0 0")
    ET.SubElement(
        j_np,
        "limit",
        lower=_fmt(lim["neck_pitch_deg"][0] * DEG),
        upper=_fmt(lim["neck_pitch_deg"][1] * DEG),
        effort=_fmt(lim["stall_other_nm"]),
        velocity=_fmt(lim["neck_vel_rads"]),
    )
    ET.SubElement(j_np, "dynamics", damping="0.05", friction=_fmt(lim["fric_nm"]))

    _add_fixed_frame(robot, "head_link", "head_camera_link", g["head_cam"])
    # REP-103 camera optical frame (+Z forward along +Y_robot, +X right, +Y down along -Z_robot)
    _add_fixed_frame(robot, "head_camera_link", "head_camera_optical_frame", (0.0, 0.0, 0.0), (-0.5 * math.pi, 0.0, 0.0))
    _add_fixed_frame(robot, "head_link", "head_display_link", (0.0, 0.066, 0.0))

    # Dual 5-DOF arms + P1 parallel grippers
    sx, sy, sz = g["shoulder"]
    l_up, l_fo, l_wr = g["l_upper"], g["l_fore"], g["l_wrist"]
    lr = g["link_radius"]
    arm_coms = coms["arm"]
    half_open = 0.5 * g["open_max"]

    for side in ("r", "l"):
        sgn = 1.0 if side == "r" else -1.0
        # Right arm axes: (1,0,0), (0,1,0), (1,0,0), (1,0,0), (0,0,1)
        # Left arm semantic mirror across x=0: (1,0,0), (0,-1,0), (1,0,0), (1,0,0), (0,0,-1)
        axes = (
            (1.0, 0.0, 0.0),
            (0.0, sgn, 0.0),
            (1.0, 0.0, 0.0),
            (1.0, 0.0, 0.0),
            (0.0, 0.0, sgn),
        )
        efforts = (
            lim["stall_s1_nm"],
            lim["stall_other_nm"],
            lim["stall_other_nm"],
            lim["stall_other_nm"],
            lim["stall_other_nm"],
        )
        vels = (
            lim["arm_vel_s14_rads"],
            lim["arm_vel_s14_rads"],
            lim["arm_vel_s14_rads"],
            lim["arm_vel_s14_rads"],
            lim["arm_vel_s5_rads"],
        )

        # Link 1: shoulder pitch hub
        l1 = ET.SubElement(robot, "link", name=f"{side}_shoulder_link")
        _add_inertial(l1, ms["shoulder"], arm_coms["shoulder"], _sphere_inertia(ms["shoulder"], 0.024))
        _add_geom_sphere(l1, "visual", (0.0, 0.0, 0.0), 0.026, "rwc_accent")
        j1 = ET.SubElement(robot, "joint", name=f"j_{side}_s1", type="revolute")
        ET.SubElement(j1, "parent", link="torso_link")
        ET.SubElement(j1, "child", link=f"{side}_shoulder_link")
        ET.SubElement(j1, "origin", xyz=_fmt_vec((sgn * sx, sy, sz)), rpy="0 0 0")
        ET.SubElement(j1, "axis", xyz=_fmt_vec(axes[0]))
        ET.SubElement(
            j1,
            "limit",
            lower=_fmt(lim["arm_deg"][0][0] * DEG),
            upper=_fmt(lim["arm_deg"][0][1] * DEG),
            effort=_fmt(efforts[0]),
            velocity=_fmt(vels[0]),
        )
        ET.SubElement(j1, "dynamics", damping="0.08", friction=_fmt(lim["fric_nm"]))

        # Link 2: upper arm (length l_up along -Z)
        l2 = ET.SubElement(robot, "link", name=f"{side}_upper_arm_link")
        _add_inertial(l2, ms["upper"], arm_coms["upper"], _cyl_inertia(ms["upper"], lr["upper"], l_up))
        for tag in ("visual", "collision"):
            _add_geom_cyl(l2, tag, (0.0, 0.0, -0.5 * l_up), (0.0, 0.0, 0.0), lr["upper"], l_up, "rwc_white")
        j2 = ET.SubElement(robot, "joint", name=f"j_{side}_s2", type="revolute")
        ET.SubElement(j2, "parent", link=f"{side}_shoulder_link")
        ET.SubElement(j2, "child", link=f"{side}_upper_arm_link")
        ET.SubElement(j2, "origin", xyz="0 0 0", rpy="0 0 0")
        ET.SubElement(j2, "axis", xyz=_fmt_vec(axes[1]))
        ET.SubElement(
            j2,
            "limit",
            lower=_fmt(lim["arm_deg"][1][0] * DEG),
            upper=_fmt(lim["arm_deg"][1][1] * DEG),
            effort=_fmt(efforts[1]),
            velocity=_fmt(vels[1]),
        )
        ET.SubElement(j2, "dynamics", damping="0.06", friction=_fmt(lim["fric_nm"]))

        # Link 3: forearm (length l_fo along -Z)
        l3 = ET.SubElement(robot, "link", name=f"{side}_forearm_link")
        _add_inertial(l3, ms["fore"], arm_coms["fore"], _cyl_inertia(ms["fore"], lr["fore"], l_fo))
        for tag in ("visual", "collision"):
            _add_geom_cyl(l3, tag, (0.0, 0.0, -0.5 * l_fo), (0.0, 0.0, 0.0), lr["fore"], l_fo, "rwc_white")
        j3 = ET.SubElement(robot, "joint", name=f"j_{side}_s3", type="revolute")
        ET.SubElement(j3, "parent", link=f"{side}_upper_arm_link")
        ET.SubElement(j3, "child", link=f"{side}_forearm_link")
        ET.SubElement(j3, "origin", xyz=_fmt_vec((0.0, 0.0, -l_up)), rpy="0 0 0")
        ET.SubElement(j3, "axis", xyz=_fmt_vec(axes[2]))
        ET.SubElement(
            j3,
            "limit",
            lower=_fmt(lim["arm_deg"][2][0] * DEG),
            upper=_fmt(lim["arm_deg"][2][1] * DEG),
            effort=_fmt(efforts[2]),
            velocity=_fmt(vels[2]),
        )
        ET.SubElement(j3, "dynamics", damping="0.06", friction=_fmt(lim["fric_nm"]))

        # Link 4: wrist pitch (length l_wr along -Z)
        l4 = ET.SubElement(robot, "link", name=f"{side}_wrist_pitch_link")
        _add_inertial(l4, ms["wrist_pitch"], arm_coms["wrist_pitch"], _cyl_inertia(ms["wrist_pitch"], lr["wrist"], l_wr))
        for tag in ("visual", "collision"):
            _add_geom_cyl(l4, tag, (0.0, 0.0, -0.5 * l_wr), (0.0, 0.0, 0.0), lr["wrist"], l_wr, "rwc_slate")
        j4 = ET.SubElement(robot, "joint", name=f"j_{side}_s4", type="revolute")
        ET.SubElement(j4, "parent", link=f"{side}_forearm_link")
        ET.SubElement(j4, "child", link=f"{side}_wrist_pitch_link")
        ET.SubElement(j4, "origin", xyz=_fmt_vec((0.0, 0.0, -l_fo)), rpy="0 0 0")
        ET.SubElement(j4, "axis", xyz=_fmt_vec(axes[3]))
        ET.SubElement(
            j4,
            "limit",
            lower=_fmt(lim["arm_deg"][3][0] * DEG),
            upper=_fmt(lim["arm_deg"][3][1] * DEG),
            effort=_fmt(efforts[3]),
            velocity=_fmt(vels[3]),
        )
        ET.SubElement(j4, "dynamics", damping="0.05", friction=_fmt(lim["fric_nm"]))

        # Link 5: wrist roll at wrist mating plane (z = -l_wr from wrist pitch)
        l5 = ET.SubElement(robot, "link", name=f"{side}_wrist_roll_link")
        _add_inertial(l5, ms["wrist_roll"], arm_coms["wrist_roll"], _cyl_inertia(ms["wrist_roll"], 0.028, 0.026))
        for tag in ("visual", "collision"):
            _add_geom_cyl(l5, tag, (0.0, 0.0, 0.013), (0.0, 0.0, 0.0), 0.028, 0.026, "rwc_accent")
        j5 = ET.SubElement(robot, "joint", name=f"j_{side}_s5", type="revolute")
        ET.SubElement(j5, "parent", link=f"{side}_wrist_pitch_link")
        ET.SubElement(j5, "child", link=f"{side}_wrist_roll_link")
        ET.SubElement(j5, "origin", xyz=_fmt_vec((0.0, 0.0, -l_wr)), rpy="0 0 0")
        ET.SubElement(j5, "axis", xyz=_fmt_vec(axes[4]))
        ET.SubElement(
            j5,
            "limit",
            lower=_fmt(lim["arm_deg"][4][0] * DEG),
            upper=_fmt(lim["arm_deg"][4][1] * DEG),
            effort=_fmt(efforts[4]),
            velocity=_fmt(vels[4]),
        )
        ET.SubElement(j5, "dynamics", damping="0.04", friction=_fmt(lim["fric_nm"]))

        # Wrist port mating frame: R_x(pi) -> +Z out along fingers, +X jaw opening axis (matches kin.py:148)
        _add_fixed_frame(robot, f"{side}_wrist_roll_link", f"{side}_wrist_port_link", (0.0, 0.0, 0.0), (math.pi, 0.0, 0.0))

        # P1 parallel gripper base + 2 symmetric fingers + TCP frames (hard & finray)
        hb = ET.SubElement(robot, "link", name=f"{side}_hand_p1_base_link")
        _add_inertial(hb, ms["hand_base"], arm_coms["hand_base"], _box_inertia(ms["hand_base"], 0.068, 0.044, 0.072))
        for tag in ("visual", "collision"):
            _add_geom_box(hb, tag, (0.0, 0.0, 0.036), (0.0, 0.0, 0.0), (0.068, 0.044, 0.072), "rwc_slate")
        j_hb = ET.SubElement(robot, "joint", name=f"j_{side}_hand_p1_base", type="fixed")
        ET.SubElement(j_hb, "parent", link=f"{side}_wrist_port_link")
        ET.SubElement(j_hb, "child", link=f"{side}_hand_p1_base_link")
        ET.SubElement(j_hb, "origin", xyz="0 0 0", rpy="0 0 0")

        for fname, fx_axis, offset_x in (("finger_a", (1.0, 0.0, 0.0), 0.008), ("finger_b", (-1.0, 0.0, 0.0), -0.008)):
            fl = ET.SubElement(robot, "link", name=f"{side}_hand_p1_{fname}_link")
            _add_inertial(fl, ms["finger"], (offset_x, 0.0, 0.092), _box_inertia(ms["finger"], 0.014, 0.024, 0.056))
            for tag in ("visual", "collision"):
                _add_geom_box(fl, tag, (offset_x, 0.0, 0.092), (0.0, 0.0, 0.0), (0.014, 0.024, 0.056), "rwc_accent")
            jf = ET.SubElement(robot, "joint", name=f"j_{side}_{fname}", type="prismatic")
            ET.SubElement(jf, "parent", link=f"{side}_hand_p1_base_link")
            ET.SubElement(jf, "child", link=f"{side}_hand_p1_{fname}_link")
            ET.SubElement(jf, "origin", xyz="0 0 0", rpy="0 0 0")
            ET.SubElement(jf, "axis", xyz=_fmt_vec(fx_axis))
            ET.SubElement(
                jf,
                "limit",
                lower="0",
                upper=_fmt(half_open),
                effort=_fmt(lim["grip_force_max"]),
                velocity=_fmt(lim["grip_vel_half_ms"]),
            )
            ET.SubElement(jf, "dynamics", damping="0.5", friction="0.1")
            if fname == "finger_b":
                ET.SubElement(jf, "mimic", joint=f"j_{side}_finger_a", multiplier="1", offset="0")

        _add_fixed_frame(robot, f"{side}_wrist_port_link", f"{side}_hand_p1_tcp_hard", (0.0, 0.0, g["tcp_hard_z"]))
        _add_fixed_frame(robot, f"{side}_wrist_port_link", f"{side}_hand_p1_tcp_finray", (0.0, 0.0, g["tcp_finray_z"]))

    ET.indent(robot, space="  ")
    return '<?xml version="1.0" encoding="utf-8"?>\n' + ET.tostring(robot, encoding="unicode") + "\n"


# ------------------------------------------------------------------ MuJoCo MJCF Builder
def _mj_inertial(parent: ET.Element, mass: float, pos, diag) -> None:
    ET.SubElement(
        parent,
        "inertial",
        pos=_fmt_vec(pos),
        mass=_fmt(mass),
        diaginertia=_fmt_vec(diag, 8),
    )


def _mj_vis_col_geom(
    parent: ET.Element,
    base_name: str,
    gtype: str,
    size: str,
    material: str,
    *,
    pos: str | None = None,
    col_class: str = "collision",
    visual_only: bool = False,
) -> None:
    """Emit Menagerie-separated visual (group 2, no contact) and collision (group 3) geoms."""
    v_attrs = {"name": f"{base_name}_vis", "class": "visual", "type": gtype, "size": size, "material": material}
    if pos is not None:
        v_attrs["pos"] = pos
    ET.SubElement(parent, "geom", **v_attrs)
    if not visual_only:
        c_attrs = {"name": f"{base_name}_col", "class": col_class, "type": gtype, "size": size}
        if pos is not None:
            c_attrs["pos"] = pos
        ET.SubElement(parent, "geom", **c_attrs)


def _robot_keyframes(spec: dict, extra_qpos: list[float] | None = None) -> list[tuple[str, list[float], list[float]]]:
    """Return canonical (name, qpos, ctrl) keyframes for scenes (robot nq=27 + optional scene free-body qpos)."""
    half_open = 0.5 * spec["geom"]["open_max"]
    tail = list(extra_qpos) if extra_qpos else []
    # Canonical Menagerie names (home / ready_manipulate / safe_retract) + kin.py legacy aliases
    key_poses = [
        ("home", spec["poses_deg"]["rest"]),
        ("ready_manipulate", spec["poses_deg"]["ready"]),
        ("safe_retract", spec["poses_deg"]["down"]),
        ("zero", (0.0, 0.0, 0.0, 0.0, 0.0)),
        ("reach", spec["poses_deg"]["reach"]),
        ("table", spec["poses_deg"]["table"]),
    ]
    out = []
    for pname, q_deg in key_poses:
        qr = [v * DEG for v in q_deg]
        qpos = (
            [0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0]   # root_free (7)
            + [0.0, 0.0, 0.0, 0.0]                # 4 wheels
            + [0.0, 0.0]                          # neck yaw/pitch
            + qr + [half_open, half_open]         # right arm (5) + open gripper (2)
            + qr + [half_open, half_open]         # left arm (5) + open gripper (2)
            + tail                                # optional scene free-body objects
        )
        ctrl = (
            [0.0, 0.0, 0.0, 0.0]                  # wheel velocities
            + [0.0, 0.0]                          # neck
            + qr + [half_open]                    # right arm + grip
            + qr + [half_open]                    # left arm + grip
        )
        out.append((pname, qpos, ctrl))
    return out


def build_mjcf_robot(spec: dict) -> str:
    """Build deterministic pure Menagerie-compliant MuJoCo MJCF for RWC-H1A (zero lights/floor/scene)."""
    mj = ET.Element("mujoco", model="rwc_h1a")
    mj.append(
        ET.Comment(
            " RealWorldClaw RWC-H1A Pure Robot MuJoCo MJCF (single-source generated by generate_description.py). "
            "Follows MuJoCo Menagerie conventions: zero <light>, zero floor/table/props inside robot XML; "
            "load scene.xml (studio) or scene_tabletop.xml (pick-and-place) via <include file=\"rwc_h1a.xml\"/>. "
            "Keyframes live in scene*.xml (per robotstudio_so101 pattern) so scenes adding <freejoint/> objects "
            "never collide with robot-only qpos lengths during MuJoCo compilation. "
            "Robot frame: +X right, +Y forward, +Z up. Design-stage computed model (10.042 kg; unprinted / untested). "
            "Joint armature=0.0235 kg*m^2 & frictionloss=0.20 N*m follow calc/sense_a.py; actuator kp/kv/damping "
            "are design-stage simulation defaults (not empirically identified on physical servos). "
            "Shoulder s1 range [-20, +120] deg follows canonical software/manifest limits. "
        )
    )

    ET.SubElement(mj, "compiler", angle="radian", coordinate="local", inertiafromgeom="false", autolimits="true")
    ET.SubElement(
        mj,
        "option",
        timestep="0.002",
        gravity="0 0 -9.81",
        integrator="implicitfast",
        cone="elliptic",
        impratio="10",
    )

    lim = spec["limits"]
    g = spec["geom"]
    ms = spec["masses_kg"]
    coms = spec["coms_m"]
    sc = spec["scene"]

    default = ET.SubElement(mj, "default")
    d_vis = ET.SubElement(default, "default", **{"class": "visual"})
    ET.SubElement(d_vis, "geom", contype="0", conaffinity="0", group="2")
    d_col = ET.SubElement(default, "default", **{"class": "collision"})
    ET.SubElement(d_col, "geom", group="3", condim="3", friction="0.5 0.005 0.0001")
    d_grip_col = ET.SubElement(default, "default", **{"class": "collision_gripper"})
    ET.SubElement(
        d_grip_col,
        "geom",
        group="3",
        condim="6",
        friction="1.0 0.005 0.0001",
        solref="0.01 1",
        priority="1",
    )
    d_arm = ET.SubElement(default, "default", **{"class": "arm_joint"})
    ET.SubElement(
        d_arm,
        "joint",
        type="hinge",
        limited="true",
        armature=_fmt(lim["rotor_kgm2"]),
        damping="0.08",
        frictionloss=_fmt(lim["fric_nm"]),
    )
    d_wheel = ET.SubElement(default, "default", **{"class": "wheel_joint"})
    ET.SubElement(d_wheel, "joint", type="hinge", limited="false", armature="0.005", damping="0.05", frictionloss=_fmt(lim["fric_nm"]))
    d_grip = ET.SubElement(default, "default", **{"class": "grip_joint"})
    ET.SubElement(d_grip, "joint", type="slide", limited="true", armature="0.01", damping="0.5", frictionloss="0.1")

    asset = ET.SubElement(mj, "asset")
    for mname, rgba in (
        ("mat_white", "0.90 0.91 0.93 1"),
        ("mat_slate", "0.26 0.30 0.35 1"),
        ("mat_accent", "0.14 0.45 0.78 1"),
        ("mat_rubber", "0.15 0.16 0.18 1"),
        ("mat_visor", "0.08 0.12 0.18 0.85"),
    ):
        ET.SubElement(asset, "material", name=mname, rgba=rgba)

    wb = ET.SubElement(mj, "worldbody")

    # ---- Robot root body (sum of all inertials inside base_link == 10.042 kg)
    base = ET.SubElement(wb, "body", name="base_link", pos="0 0 0")
    ET.SubElement(base, "freejoint", name="root_free")
    _mj_inertial(base, ms["base"], coms["base"], _cyl_inertia(ms["base"], 0.205, 0.160))
    _mj_vis_col_geom(base, "base_chassis", "cylinder", "0.195 0.060", "mat_slate", pos="0 0 0.090")
    _mj_vis_col_geom(base, "base_pelvis", "cylinder", "0.115 0.035", "mat_white", pos="0 0 0.185")
    _mj_vis_col_geom(base, "base_spine", "cylinder", "0.033 0.080", "mat_slate", pos="0 0 0.300")
    ET.SubElement(base, "site", name="imu_site", pos=_fmt_vec(spec["sensors"]["imu_pos"]), size="0.008", rgba="0.9 0.5 0.1 1")

    # 20 Guard ToF sites (+Z = laser viewing direction)
    for s in spec["sensors"]["collar"]:
        ET.SubElement(base, "site", name=s["name"], pos=_fmt_vec(s["pos"]), quat=_fmt_vec(s["quat"]), size="0.004", rgba="0.1 0.8 0.2 0.8")
    for s in spec["sensors"]["edge"]:
        ET.SubElement(base, "site", name=s["name"], pos=_fmt_vec(s["pos"]), quat=_fmt_vec(s["quat"]), size="0.004", rgba="0.9 0.2 0.2 0.8")

    # 4 X-omni wheels
    wheel_names = ("wheel_fr", "wheel_fl", "wheel_rl", "wheel_rr")
    w_iner = _cyl_inertia(ms["wheel"], g["wheel_r"], g["wheel_w"])
    for wname, phi_deg in zip(wheel_names, g["wheel_phi_deg"]):
        phi = phi_deg * DEG
        ca, sa = math.cos(phi), math.sin(phi)
        quat_w = _rot_to_quat(_basis_from_z_and_x((ca, sa, 0.0), (-sa, ca, 0.0)))
        wb_body = ET.SubElement(
            base,
            "body",
            name=wname,
            pos=_fmt_vec((g["base_r"] * ca, g["base_r"] * sa, g["wheel_r"])),
            quat=_fmt_vec(quat_w),
        )
        _mj_inertial(wb_body, ms["wheel"], (0.0, 0.0, 0.0), w_iner)
        ET.SubElement(wb_body, "joint", name=f"j_{wname}", **{"class": "wheel_joint"}, axis="0 0 1")
        _mj_vis_col_geom(wb_body, wname, "cylinder", _fmt_vec((g["wheel_r"], 0.5 * g["wheel_w"])), "mat_rubber")

    # Torso
    t_lo, t_hi = g["torso_box_lo"], g["torso_box_hi"]
    t_half = tuple(0.5 * (hi - lo) for lo, hi in zip(t_lo, t_hi))
    t_mid = tuple(0.5 * (lo + hi) for lo, hi in zip(t_lo, t_hi))
    torso = ET.SubElement(base, "body", name="torso_link", pos="0 0 0")
    _mj_inertial(torso, ms["torso"], coms["torso"], _box_inertia(ms["torso"], *(2.0 * h for h in t_half)))
    _mj_vis_col_geom(torso, "torso", "box", _fmt_vec(t_half), "mat_white", pos=_fmt_vec(t_mid))

    # 2-DOF Neck + Head + Camera
    ny = ET.SubElement(torso, "body", name="neck_yaw_link", pos=_fmt_vec((0.0, 0.0, g["neck_yaw_z"])))
    _mj_inertial(ny, ms["neck_yaw"], coms["neck_yaw"], _cyl_inertia(ms["neck_yaw"], 0.036, 0.065))
    ET.SubElement(
        ny,
        "joint",
        name="j_neck_yaw",
        **{"class": "arm_joint"},
        axis="0 0 1",
        range=_fmt_vec((lim["neck_yaw_deg"][0] * DEG, lim["neck_yaw_deg"][1] * DEG)),
    )
    _mj_vis_col_geom(ny, "neck_yaw", "cylinder", "0.036 0.0325", "mat_slate", pos="0 0 0.032")

    hd = ET.SubElement(ny, "body", name="head_link", pos=_fmt_vec((0.0, 0.0, g["neck_pitch_dz"])))
    _mj_inertial(hd, ms["head"], coms["head"], _sphere_inertia(ms["head"], 0.085))
    ET.SubElement(
        hd,
        "joint",
        name="j_neck_pitch",
        **{"class": "arm_joint"},
        axis="1 0 0",
        range=_fmt_vec((lim["neck_pitch_deg"][0] * DEG, lim["neck_pitch_deg"][1] * DEG)),
    )
    _mj_vis_col_geom(hd, "head", "box", "0.0825 0.065 0.061", "mat_white")
    _mj_vis_col_geom(hd, "head_visor", "box", "0.0675 0.003 0.041", "mat_visor", pos="0 0.066 0", visual_only=True)
    # MuJoCo camera looks along local -Z; xyaxes="1 0 0 0 0 1" => +X right, +Y up, -Z forward (+Y_robot)
    ET.SubElement(hd, "camera", name="head_rgb", pos=_fmt_vec(g["head_cam"]), xyaxes="1 0 0 0 0 1", fovy=_fmt(sc["cam_vfov_deg"], 2))
    ET.SubElement(hd, "site", name="head_camera_site", pos=_fmt_vec(g["head_cam"]), size="0.005", rgba="0.2 0.7 0.9 1")

    # Dual 5-DOF Arms + P1 Parallel Grippers
    sx, sy, sz = g["shoulder"]
    l_up, l_fo, l_wr = g["l_upper"], g["l_fore"], g["l_wrist"]
    lr = g["link_radius"]
    arm_coms = coms["arm"]
    half_open = 0.5 * g["open_max"]

    # R_x(pi) quaternion = (0, 1, 0, 0)
    rx_pi_quat = "0 1 0 0"
    exclude_pairs = [
        ("base_link", "torso_link"),
        ("torso_link", "neck_yaw_link"),
        ("neck_yaw_link", "head_link"),
    ]
    for wname in wheel_names:
        exclude_pairs.append(("base_link", wname))

    for side in ("r", "l"):
        sgn = 1.0 if side == "r" else -1.0
        axes = (
            (1.0, 0.0, 0.0),
            (0.0, sgn, 0.0),
            (1.0, 0.0, 0.0),
            (1.0, 0.0, 0.0),
            (0.0, 0.0, sgn),
        )
        b1 = ET.SubElement(torso, "body", name=f"{side}_shoulder_link", pos=_fmt_vec((sgn * sx, sy, sz)))
        _mj_inertial(b1, ms["shoulder"], arm_coms["shoulder"], _sphere_inertia(ms["shoulder"], 0.024))
        ET.SubElement(
            b1,
            "joint",
            name=f"j_{side}_s1",
            **{"class": "arm_joint"},
            axis=_fmt_vec(axes[0]),
            range=_fmt_vec((lim["arm_deg"][0][0] * DEG, lim["arm_deg"][0][1] * DEG)),
        )
        _mj_vis_col_geom(b1, f"{side}_shoulder", "sphere", "0.026", "mat_accent", visual_only=True)

        b2 = ET.SubElement(b1, "body", name=f"{side}_upper_arm_link", pos="0 0 0")
        _mj_inertial(b2, ms["upper"], arm_coms["upper"], _cyl_inertia(ms["upper"], lr["upper"], l_up))
        ET.SubElement(
            b2,
            "joint",
            name=f"j_{side}_s2",
            **{"class": "arm_joint"},
            axis=_fmt_vec(axes[1]),
            range=_fmt_vec((lim["arm_deg"][1][0] * DEG, lim["arm_deg"][1][1] * DEG)),
        )
        _mj_vis_col_geom(
            b2,
            f"{side}_upper_arm",
            "cylinder",
            _fmt_vec((lr["upper"], 0.5 * l_up)),
            "mat_white",
            pos=_fmt_vec((0.0, 0.0, -0.5 * l_up)),
        )

        b3 = ET.SubElement(b2, "body", name=f"{side}_forearm_link", pos=_fmt_vec((0.0, 0.0, -l_up)))
        _mj_inertial(b3, ms["fore"], arm_coms["fore"], _cyl_inertia(ms["fore"], lr["fore"], l_fo))
        ET.SubElement(
            b3,
            "joint",
            name=f"j_{side}_s3",
            **{"class": "arm_joint"},
            axis=_fmt_vec(axes[2]),
            range=_fmt_vec((lim["arm_deg"][2][0] * DEG, lim["arm_deg"][2][1] * DEG)),
        )
        _mj_vis_col_geom(
            b3,
            f"{side}_forearm",
            "cylinder",
            _fmt_vec((lr["fore"], 0.5 * l_fo)),
            "mat_white",
            pos=_fmt_vec((0.0, 0.0, -0.5 * l_fo)),
        )

        b4 = ET.SubElement(b3, "body", name=f"{side}_wrist_pitch_link", pos=_fmt_vec((0.0, 0.0, -l_fo)))
        _mj_inertial(b4, ms["wrist_pitch"], arm_coms["wrist_pitch"], _cyl_inertia(ms["wrist_pitch"], lr["wrist"], l_wr))
        ET.SubElement(
            b4,
            "joint",
            name=f"j_{side}_s4",
            **{"class": "arm_joint"},
            axis=_fmt_vec(axes[3]),
            range=_fmt_vec((lim["arm_deg"][3][0] * DEG, lim["arm_deg"][3][1] * DEG)),
        )
        _mj_vis_col_geom(
            b4,
            f"{side}_wrist_pitch",
            "cylinder",
            _fmt_vec((lr["wrist"], 0.5 * l_wr)),
            "mat_slate",
            pos=_fmt_vec((0.0, 0.0, -0.5 * l_wr)),
        )

        b5 = ET.SubElement(b4, "body", name=f"{side}_wrist_roll_link", pos=_fmt_vec((0.0, 0.0, -l_wr)))
        _mj_inertial(b5, ms["wrist_roll"], arm_coms["wrist_roll"], _cyl_inertia(ms["wrist_roll"], 0.028, 0.026))
        ET.SubElement(
            b5,
            "joint",
            name=f"j_{side}_s5",
            **{"class": "arm_joint"},
            axis=_fmt_vec(axes[4]),
            range=_fmt_vec((lim["arm_deg"][4][0] * DEG, lim["arm_deg"][4][1] * DEG)),
        )
        _mj_vis_col_geom(b5, f"{side}_wrist_roll", "cylinder", "0.028 0.013", "mat_accent", pos="0 0 0.013")

        # P1 hand base rotated by R_x(pi) so +Z points out along fingers (matches kin.py port frame)
        hb = ET.SubElement(b5, "body", name=f"{side}_hand_p1_base_link", pos="0 0 0", quat=rx_pi_quat)
        _mj_inertial(hb, ms["hand_base"], arm_coms["hand_base"], _box_inertia(ms["hand_base"], 0.068, 0.044, 0.072))
        _mj_vis_col_geom(hb, f"{side}_hand_p1_base", "box", "0.034 0.022 0.036", "mat_slate", pos="0 0 0.036")
        ET.SubElement(hb, "site", name=f"{side}_tcp_hard", pos=_fmt_vec((0.0, 0.0, g["tcp_hard_z"])), size="0.005", rgba="0.1 0.9 0.4 1")
        ET.SubElement(hb, "site", name=f"{side}_tcp_finray", pos=_fmt_vec((0.0, 0.0, g["tcp_finray_z"])), size="0.005", rgba="0.9 0.8 0.1 1")

        for fname, fx_axis, offset_x in (("finger_a", (1.0, 0.0, 0.0), 0.008), ("finger_b", (-1.0, 0.0, 0.0), -0.008)):
            fb = ET.SubElement(hb, "body", name=f"{side}_hand_p1_{fname}_link", pos="0 0 0")
            _mj_inertial(fb, ms["finger"], (offset_x, 0.0, 0.092), _box_inertia(ms["finger"], 0.014, 0.024, 0.056))
            ET.SubElement(
                fb,
                "joint",
                name=f"j_{side}_{fname}",
                **{"class": "grip_joint"},
                axis=_fmt_vec(fx_axis),
                range=_fmt_vec((0.0, half_open)),
            )
            _mj_vis_col_geom(
                fb,
                f"{side}_hand_p1_{fname}",
                "box",
                "0.007 0.012 0.028",
                "mat_accent",
                pos=_fmt_vec((offset_x, 0.0, 0.092)),
                col_class="collision_gripper",
            )
            if fname == "finger_a":
                # P1 A-finger 2 kg load-cell touch sensor pad
                ET.SubElement(fb, "site", name=f"{side}_finger_a_pad", pos="0.001 0 0.1085", type="box", size="0.002 0.010 0.012", rgba="0.9 0.3 0.1 0.6")

        exclude_pairs.extend([
            ("torso_link", f"{side}_shoulder_link"),
            ("torso_link", f"{side}_upper_arm_link"),
            (f"{side}_shoulder_link", f"{side}_upper_arm_link"),
            (f"{side}_upper_arm_link", f"{side}_forearm_link"),
            (f"{side}_forearm_link", f"{side}_wrist_pitch_link"),
            (f"{side}_wrist_pitch_link", f"{side}_wrist_roll_link"),
            (f"{side}_wrist_pitch_link", f"{side}_hand_p1_base_link"),
            (f"{side}_wrist_roll_link", f"{side}_hand_p1_base_link"),
            (f"{side}_hand_p1_base_link", f"{side}_hand_p1_finger_a_link"),
            (f"{side}_hand_p1_base_link", f"{side}_hand_p1_finger_b_link"),
            (f"{side}_hand_p1_finger_a_link", f"{side}_hand_p1_finger_b_link"),
        ])

    # ---- Equality constraints (coupled parallel P1 fingers)
    eq = ET.SubElement(mj, "equality")
    for side in ("r", "l"):
        ET.SubElement(eq, "joint", name=f"eq_{side}_grip", joint1=f"j_{side}_finger_b", joint2=f"j_{side}_finger_a", polycoef="0 1 0 0 0")

    # ---- Robot-internal contact exclusions (scene-specific pairs live in scene*.xml)
    contact = ET.SubElement(mj, "contact")
    for b1_name, b2_name in exclude_pairs:
        ET.SubElement(contact, "exclude", body1=b1_name, body2=b2_name)

    # ---- Actuators (18 independent DOF; design-stage simulation kp/kv, datasheet stall forcerange)
    act = ET.SubElement(mj, "actuator")
    act_names = []
    for wname in wheel_names:
        aname = f"act_{wname}"
        ET.SubElement(
            act,
            "velocity",
            name=aname,
            joint=f"j_{wname}",
            kv="0.8",
            ctrllimited="true",
            ctrlrange=_fmt_vec((-lim["wheel_vel_rads"], lim["wheel_vel_rads"])),
            forcelimited="true",
            forcerange=_fmt_vec((-lim["stall_other_nm"], lim["stall_other_nm"])),
        )
        act_names.append(aname)
    for jname, deg_lim in (("j_neck_yaw", lim["neck_yaw_deg"]), ("j_neck_pitch", lim["neck_pitch_deg"])):
        aname = f"act_{jname[2:]}"
        ET.SubElement(
            act,
            "position",
            name=aname,
            joint=jname,
            kp="8.0",
            kv="0.5",
            ctrllimited="true",
            ctrlrange=_fmt_vec((deg_lim[0] * DEG, deg_lim[1] * DEG)),
            forcelimited="true",
            forcerange=_fmt_vec((-lim["stall_other_nm"], lim["stall_other_nm"])),
        )
        act_names.append(aname)
    for side in ("r", "l"):
        for idx_j in range(5):
            jname = f"j_{side}_s{idx_j + 1}"
            aname = f"act_{side}_s{idx_j + 1}"
            stall = lim["stall_s1_nm"] if idx_j == 0 else lim["stall_other_nm"]
            kp = "25.0" if idx_j == 0 else "15.0"
            lo_d, hi_d = lim["arm_deg"][idx_j]
            ET.SubElement(
                act,
                "position",
                name=aname,
                joint=jname,
                kp=kp,
                kv="1.0",
                ctrllimited="true",
                ctrlrange=_fmt_vec((lo_d * DEG, hi_d * DEG)),
                forcelimited="true",
                forcerange=_fmt_vec((-stall, stall)),
            )
            act_names.append(aname)
        aname = f"act_{side}_grip"
        ET.SubElement(
            act,
            "position",
            name=aname,
            joint=f"j_{side}_finger_a",
            kp="120.0",
            kv="5.0",
            ctrllimited="true",
            ctrlrange=_fmt_vec((0.0, half_open)),
            forcelimited="true",
            forcerange=_fmt_vec((-lim["grip_force_max"], lim["grip_force_max"])),
        )
        act_names.append(aname)

    # ---- Sensors (79 total: 3 IMU + 54 jointpos/jointvel/actuatorfrc + 2 P1 load cells + 20 ToF rangefinders)
    sens = ET.SubElement(mj, "sensor")
    ET.SubElement(sens, "accelerometer", name="imu_accel", site="imu_site")
    ET.SubElement(sens, "gyro", name="imu_gyro", site="imu_site")
    ET.SubElement(sens, "framequat", name="imu_quat", objtype="site", objname="imu_site")
    actuated_joints = [
        "j_wheel_fr", "j_wheel_fl", "j_wheel_rl", "j_wheel_rr",
        "j_neck_yaw", "j_neck_pitch",
        "j_r_s1", "j_r_s2", "j_r_s3", "j_r_s4", "j_r_s5", "j_r_finger_a",
        "j_l_s1", "j_l_s2", "j_l_s3", "j_l_s4", "j_l_s5", "j_l_finger_a",
    ]
    for jname, aname in zip(actuated_joints, act_names):
        short = jname[2:]
        ET.SubElement(sens, "jointpos", name=f"pos_{short}", joint=jname)
        ET.SubElement(sens, "jointvel", name=f"vel_{short}", joint=jname)
        ET.SubElement(sens, "actuatorfrc", name=f"frc_{short}", actuator=aname)
    ET.SubElement(sens, "touch", name="r_grip_force", site="r_finger_a_pad")
    ET.SubElement(sens, "touch", name="l_grip_force", site="l_finger_a_pad")
    for s in spec["sensors"]["collar"]:
        ET.SubElement(sens, "rangefinder", name=f"rf_{s['name']}", site=s["name"], cutoff="2.0")
    for s in spec["sensors"]["edge"]:
        ET.SubElement(sens, "rangefinder", name=f"rf_{s['name']}", site=s["name"], cutoff="0.5")

    ET.indent(mj, space="  ")
    return '<?xml version="1.0" encoding="utf-8"?>\n' + ET.tostring(mj, encoding="unicode") + "\n"


def _add_studio_visuals_and_floor(mj: ET.Element, center: str, extent: str) -> tuple[ET.Element, ET.Element]:
    """Attach standard Menagerie studio visual, skybox/groundplane assets, light, and floor."""
    ET.SubElement(mj, "statistic", center=center, extent=extent)
    vis = ET.SubElement(mj, "visual")
    ET.SubElement(vis, "headlight", diffuse="0.6 0.6 0.6", ambient="0.3 0.3 0.3", specular="0 0 0")
    ET.SubElement(vis, "rgba", haze="0.15 0.25 0.35 1")
    ET.SubElement(vis, "global", azimuth="140", elevation="-20")

    asset = ET.SubElement(mj, "asset")
    ET.SubElement(asset, "texture", type="skybox", builtin="gradient", rgb1="0.3 0.5 0.7", rgb2="0 0 0", width="512", height="3072")
    ET.SubElement(
        asset,
        "texture",
        type="2d",
        name="groundplane",
        builtin="checker",
        mark="edge",
        rgb1="0.2 0.3 0.4",
        rgb2="0.1 0.2 0.3",
        markrgb="0.8 0.8 0.8",
        width="300",
        height="300",
    )
    ET.SubElement(asset, "material", name="groundplane", texture="groundplane", texuniform="true", texrepeat="5 5", reflectance="0.2")

    wb = ET.SubElement(mj, "worldbody")
    ET.SubElement(wb, "light", pos="0 0.8 2.4", dir="0 -0.2 -1", directional="true")
    ET.SubElement(
        wb,
        "geom",
        name="floor",
        size="0 0 0.05",
        pos="0 0 0",
        type="plane",
        material="groundplane",
        friction="0.5 0.005 0.0001",
    )
    return asset, wb


def build_mjcf_scene_studio(spec: dict) -> str:
    """Build Menagerie-compliant studio scene.xml (<include file="rwc_h1a.xml"/>, nq=27, nu=18)."""
    mj = ET.Element("mujoco", model="rwc_h1a_scene")
    mj.append(
        ET.Comment(
            " RealWorldClaw RWC-H1A MuJoCo Menagerie studio scene (generated by generate_description.py). "
            "Includes pure robot rwc_h1a.xml with skybox, directional light, floor, and robot-only keyframes (nq=27, nu=18). "
        )
    )
    ET.SubElement(mj, "include", file="rwc_h1a.xml")
    _add_studio_visuals_and_floor(mj, center="0 0 0.45", extent="1.2")

    contact = ET.SubElement(mj, "contact")
    for wname in ("wheel_fr", "wheel_fl", "wheel_rl", "wheel_rr"):
        ET.SubElement(contact, "pair", geom1="floor", geom2=f"{wname}_col", friction="0.5 0.04 0.001 0.0001 0.0001")

    kf = ET.SubElement(mj, "keyframe")
    for pname, qpos, ctrl in _robot_keyframes(spec):
        ET.SubElement(kf, "key", name=pname, qpos=_fmt_vec(qpos), ctrl=_fmt_vec(ctrl))

    ET.indent(mj, space="  ")
    return '<?xml version="1.0" encoding="utf-8"?>\n' + ET.tostring(mj, encoding="unicode") + "\n"


def build_mjcf_scene_tabletop(spec: dict) -> str:
    """Build tabletop pick-and-place scene_tabletop.xml (<include file="rwc_h1a.xml"/>, nq=48, nu=18)."""
    mj = ET.Element("mujoco", model="rwc_h1a_tabletop_scene")
    mj.append(
        ET.Comment(
            " RealWorldClaw RWC-H1A MuJoCo tabletop manipulation scene (generated by generate_description.py). "
            "Includes pure robot rwc_h1a.xml plus table, bin_a, and 3 free-body cubes matching "
            "software/rust-pilot/crates/rwc-core/src/scene.rs (nq=48 = 27 robot + 21 cubes, nu=18). "
        )
    )
    ET.SubElement(mj, "include", file="rwc_h1a.xml")
    asset, wb = _add_studio_visuals_and_floor(mj, center="0 0.15 0.48", extent="1.3")

    for mname, rgba in (
        ("mat_table", "0.78 0.72 0.64 1"),
        ("mat_bin", "0.35 0.40 0.48 1"),
        ("mat_red", "0.88 0.32 0.32 1"),
        ("mat_teal", "0.15 0.78 0.73 1"),
        ("mat_amber", "0.90 0.66 0.24 1"),
    ):
        ET.SubElement(asset, "material", name=mname, rgba=rgba)

    sc = spec["scene"]
    tb = sc["table"]
    tx = 0.5 * (tb["x_min_mm"] + tb["x_max_mm"]) * MM
    ty = 0.5 * (tb["y_min_mm"] + tb["y_max_mm"]) * MM
    thx = 0.5 * (tb["x_max_mm"] - tb["x_min_mm"]) * MM
    thy = 0.5 * (tb["y_max_mm"] - tb["y_min_mm"]) * MM
    tz_top = tb["z_mm"] * MM
    t_thick = 0.020
    scene_table = ET.SubElement(wb, "body", name="scene_table", pos="0 0 0")
    _mj_vis_col_geom(
        scene_table,
        "scene_table_top",
        "box",
        _fmt_vec((thx, thy, 0.5 * t_thick)),
        "mat_table",
        pos=_fmt_vec((tx, ty, tz_top - 0.5 * t_thick)),
    )

    bn = sc["bin"]
    bx = 0.5 * (bn["x_min_mm"] + bn["x_max_mm"]) * MM
    by = 0.5 * (bn["y_min_mm"] + bn["y_max_mm"]) * MM
    bhx = 0.5 * (bn["x_max_mm"] - bn["x_min_mm"]) * MM
    bhy = 0.5 * (bn["y_max_mm"] - bn["y_min_mm"]) * MM
    bfz = bn["floor_z_mm"] * MM
    bwh = bn["wall_height_mm"] * MM
    bwt = bn["wall_thickness_mm"] * MM
    scene_bin = ET.SubElement(wb, "body", name="scene_bin_a", pos="0 0 0")
    _mj_vis_col_geom(scene_bin, "scene_bin_floor", "box", _fmt_vec((bhx, bhy, 0.002)), "mat_bin", pos=_fmt_vec((bx, by, bfz - 0.002)))
    _mj_vis_col_geom(scene_bin, "scene_bin_w_xp", "box", _fmt_vec((0.5 * bwt, bhy, 0.5 * bwh)), "mat_bin", pos=_fmt_vec((bx + bhx - 0.5 * bwt, by, bfz + 0.5 * bwh)))
    _mj_vis_col_geom(scene_bin, "scene_bin_w_xm", "box", _fmt_vec((0.5 * bwt, bhy, 0.5 * bwh)), "mat_bin", pos=_fmt_vec((bx - bhx + 0.5 * bwt, by, bfz + 0.5 * bwh)))
    _mj_vis_col_geom(scene_bin, "scene_bin_w_yp", "box", _fmt_vec((bhx, 0.5 * bwt, 0.5 * bwh)), "mat_bin", pos=_fmt_vec((bx, by + bhy - 0.5 * bwt, bfz + 0.5 * bwh)))
    _mj_vis_col_geom(scene_bin, "scene_bin_w_ym", "box", _fmt_vec((bhx, 0.5 * bwt, 0.5 * bwh)), "mat_bin", pos=_fmt_vec((bx, by - bhy + 0.5 * bwt, bfz + 0.5 * bwh)))

    cube_mats = {"red_cube": "mat_red", "teal_cube": "mat_teal", "amber_cube": "mat_amber"}
    cube_qpos_init: list[float] = []
    for blk in sc["blocks"]:
        cpos = tuple(v * MM for v in blk["pos_mm"])
        cs = blk["size_mm"] * MM
        cm = blk["mass_g"] * G_KG
        cb = ET.SubElement(wb, "body", name=f"scene_{blk['id']}", pos=_fmt_vec(cpos))
        ET.SubElement(cb, "freejoint", name=f"j_scene_{blk['id']}")
        _mj_inertial(cb, cm, (0.0, 0.0, 0.0), _box_inertia(cm, cs, cs, cs))
        ET.SubElement(
            cb,
            "geom",
            name=f"scene_{blk['id']}_vis",
            **{"class": "visual"},
            type="box",
            size=_fmt_vec((0.5 * cs, 0.5 * cs, 0.5 * cs)),
            material=cube_mats[blk["id"]],
        )
        ET.SubElement(
            cb,
            "geom",
            name=f"scene_{blk['id']}_col",
            **{"class": "collision"},
            type="box",
            size=_fmt_vec((0.5 * cs, 0.5 * cs, 0.5 * cs)),
            friction="0.8 0.005 0.0001",
            solref="0.01 1",
        )
        cube_qpos_init.extend([cpos[0], cpos[1], cpos[2], 1.0, 0.0, 0.0, 0.0])

    contact = ET.SubElement(mj, "contact")
    for wname in ("wheel_fr", "wheel_fl", "wheel_rl", "wheel_rr"):
        ET.SubElement(contact, "pair", geom1="floor", geom2=f"{wname}_col", friction="0.5 0.04 0.001 0.0001 0.0001")
    for blk in sc["blocks"]:
        for side in ("r", "l"):
            for fname in ("finger_a", "finger_b"):
                ET.SubElement(
                    contact,
                    "pair",
                    geom1=f"{side}_hand_p1_{fname}_col",
                    geom2=f"scene_{blk['id']}_col",
                    condim="6",
                    friction="1.0 1.0 0.005 0.0001 0.0001",
                    solref="0.01 1",
                )

    kf = ET.SubElement(mj, "keyframe")
    for pname, qpos, ctrl in _robot_keyframes(spec, extra_qpos=cube_qpos_init):
        ET.SubElement(kf, "key", name=pname, qpos=_fmt_vec(qpos), ctrl=_fmt_vec(ctrl))

    ET.indent(mj, space="  ")
    return '<?xml version="1.0" encoding="utf-8"?>\n' + ET.tostring(mj, encoding="unicode") + "\n"


def generate(out_dir: Path = DESC_DIR) -> dict[str, tuple[Path, str]]:
    spec = load_spec()
    return {
        "urdf": (out_dir / "rwc_h1a.urdf", build_urdf(spec)),
        "mjcf": (out_dir / "rwc_h1a.xml", build_mjcf_robot(spec)),
        "scene": (out_dir / "scene.xml", build_mjcf_scene_studio(spec)),
        "scene_tabletop": (out_dir / "scene_tabletop.xml", build_mjcf_scene_tabletop(spec)),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Generate deterministic RWC-H1A URDF and MuJoCo Menagerie MJCF files.")
    ap.add_argument("--out-dir", type=Path, default=DESC_DIR, help="Output directory (defaults to description/).")
    ap.add_argument("--check", action="store_true", help="Fail if on-disk files differ from freshly generated output.")
    args = ap.parse_args(argv)

    outputs = generate(args.out_dir)
    if args.check:
        diffs = []
        for _, (path, text) in outputs.items():
            if not path.is_file() or path.read_text(encoding="utf-8") != text:
                diffs.append(str(path))
        if diffs:
            print("STALE description files (re-run generate_description.py):", ", ".join(diffs), file=sys.stderr)
            return 1
        print("OK: on-disk URDF & Menagerie MJCF files (rwc_h1a.xml, scene.xml, scene_tabletop.xml) match generator bit-for-bit.")
        return 0

    args.out_dir.mkdir(parents=True, exist_ok=True)
    for kind, (path, text) in outputs.items():
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        sha = hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]
        print(f"wrote {os.path.relpath(path, REPO_ROOT)} ({len(text.encode('utf-8'))} B, sha256={sha}...)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
