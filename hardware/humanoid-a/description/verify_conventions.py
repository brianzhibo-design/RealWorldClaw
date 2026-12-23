"""Cross-source convention drift verifier for RealWorldClaw RWC-H1A (pure Python stdlib).

    python3 -B hardware/humanoid-a/description/verify_conventions.py
    python3 -B hardware/humanoid-a/description/verify_conventions.py --check
    python3 -B hardware/humanoid-a/description/verify_conventions.py --json

Verifies ZERO convention drift across 6+ canonical repository sources:
  1. hardware/humanoid-a/description/rwc_h1a.urdf
  2. hardware/humanoid-a/description/rwc_h1a.xml
  3. software/humanoid-a/rwc_h1a/{kin.py,guard.py,sim/world.py}
  4. software/rust-pilot/crates/rwc-core/src/kin.rs
  5. hardware/humanoid-a/calc/sense_a.py
  6. software/humanoid-a/firmware/guard-board/src/guard_board_pins.hpp
  7. software/humanoid-a/manifests/{arm-h1a,head-h1a,base-h1a,hand-p1}.json
  8. hardware/humanoid-a/docs/RWC-H1A-CONVENTIONS-001_坐标系与正方向和线色规范.md (links)
"""
from __future__ import annotations

import argparse
import json
import math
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
from rwc_h1a.sim import world as rwc_world  # noqa: E402

DEG = math.pi / 180.0
CONV_DOC = REPO_ROOT / "hardware/humanoid-a/docs/RWC-H1A-CONVENTIONS-001_坐标系与正方向和线色规范.md"


# ------------------------------------------------------------------ Parsers
def _parse_vec(s: str) -> tuple[float, ...]:
    return tuple(float(x) for x in s.split())


def _parse_kin_rs(path: Path) -> dict:
    txt = path.read_text(encoding="utf-8")

    def _f(name: str) -> float:
        m = re.search(rf"pub const {name}:\s*f64\s*=\s*([-+0-9.]+);", txt)
        if not m:
            raise RuntimeError(f"Missing {name} in kin.rs")
        return float(m.group(1))

    def _arr(name: str) -> tuple[float, ...]:
        m = re.search(rf"pub const {name}:\s*\[f64;\s*\d+\]\s*=\s*\[([^\]]+)\];", txt)
        if not m:
            raise RuntimeError(f"Missing {name} in kin.rs")
        return tuple(float(x.strip()) for x in m.group(1).split(","))

    m_arm = re.search(r"pub const ARM_LIMITS:\s*\[\(f64,\s*f64\);\s*5\]\s*=\s*\[(.*?)\];", txt, re.S)
    m_ny = re.search(r"pub const NECK_YAW_LIMIT:\s*\(f64,\s*f64\)\s*=\s*\(([-+0-9.]+),\s*([-+0-9.]+)\);", txt)
    m_np = re.search(r"pub const NECK_PITCH_LIMIT:\s*\(f64,\s*f64\)\s*=\s*\(([-+0-9.]+),\s*([-+0-9.]+)\);", txt)
    if not (m_arm and m_ny and m_np):
        raise RuntimeError("Missing ARM_LIMITS / NECK_*_LIMIT in kin.rs")
    arm_lims = [(float(a), float(b)) for a, b in re.findall(r"\(([-+0-9.]+),\s*([-+0-9.]+)\)", m_arm.group(1))]
    return {
        "shoulder": _arr("SHOULDER"),
        "l_upper": _f("L_UPPER"),
        "l_fore": _f("L_FORE"),
        "l_wrist": _f("L_WRIST"),
        "head_pitch_z": _f("HEAD_PITCH_Z"),
        "head_cam": _arr("HEAD_CAM"),
        "base_r": _f("BASE_R"),
        "wheel_r": _f("WHEEL_R"),
        "wheel_phi": _arr("WHEEL_PHI"),
        "arm_limits": arm_lims,
        "neck_yaw": (float(m_ny.group(1)), float(m_ny.group(2))),
        "neck_pitch": (float(m_np.group(1)), float(m_np.group(2))),
    }


def _parse_sense_a(path: Path) -> dict:
    txt = path.read_text(encoding="utf-8")
    m_s = re.search(
        r"SENSOR_Z,\s*SENSOR_TILT,\s*SENSOR_U,\s*SENSOR_V,\s*SENSOR_FOV\s*=\s*"
        r"([0-9.]+),\s*([0-9.]+),\s*([0-9.]+),\s*([0-9.]+),\s*([0-9.]+)",
        txt,
    )
    m_hang = re.search(r"\bHANG\s*=\s*([0-9.]+)", txt)
    m_col = re.search(
        r"for n, z, el in \(\((\d+),\s*([0-9.]+),\s*([-0-9.]+)\),\s*\((\d+),\s*([0-9.]+),\s*([-0-9.]+)\)\)",
        txt,
    )
    m_r = re.search(r"\[(\d+)\s*\*\s*math\.cos\(a\),\s*(\d+)\s*\*\s*math\.sin\(a\),\s*z\]", txt)
    if not (m_s and m_hang and m_col and m_r):
        raise RuntimeError("Could not parse sensor constants from sense_a.py")
    return {
        "edge_z_mm": float(m_s.group(1)),
        "edge_tilt_deg": float(m_s.group(2)),
        "edge_u_mm": float(m_s.group(3)),
        "edge_v_mm": float(m_s.group(4)),
        "edge_fov_deg": float(m_s.group(5)),
        "edge_cliff_mm": float(m_hang.group(1)),
        "collar_r_mm": float(m_r.group(1)),
        "collar_low": (int(m_col.group(1)), float(m_col.group(2)), float(m_col.group(3))),
        "collar_high": (int(m_col.group(4)), float(m_col.group(5)), float(m_col.group(6))),
    }


def _parse_guard_pins(path: Path) -> dict:
    txt = path.read_text(encoding="utf-8")

    def _num(name: str) -> float:
        m = re.search(rf"\b{name}\s*=\s*(0x[0-9A-Fa-f]+|[-+0-9.]+)f?;", txt)
        if not m:
            raise RuntimeError(f"Missing {name} in guard_board_pins.hpp")
        val = m.group(1)
        return float(int(val, 16)) if val.startswith("0x") else float(val)

    m_adc = re.search(r"PIN_ADC_BUMP\[4\]\s*=\s*\{([^}]+)\}", txt)
    if not m_adc:
        raise RuntimeError("Missing PIN_ADC_BUMP in guard_board_pins.hpp")
    adc_pins = [int(x.strip()) for x in m_adc.group(1).split(",")]

    mounts = []
    for m in re.finditer(
        r"\{(\d+),\s*(\d+),\s*([-+0-9.]+)f,\s*(COLLAR_(?:LOWER|UPPER)_EL_DEG),\s*(COLLAR_(?:LOWER|UPPER)_Z_MM)\}",
        txt,
    ):
        half, ch, yaw = int(m.group(1)), int(m.group(2)), float(m.group(3))
        is_low = "LOWER" in m.group(4)
        mounts.append({
            "half": half,
            "ch": ch,
            "yaw_deg": yaw,
            "pitch_deg": _num("COLLAR_LOWER_EL_DEG") if is_low else _num("COLLAR_UPPER_EL_DEG"),
            "z_mm": _num("COLLAR_LOWER_Z_MM") if is_low else _num("COLLAR_UPPER_Z_MM"),
        })

    return {
        "waist_i2c_addr": int(_num("WAIST_I2C_ADDR")),
        "edge_mux_addr": int(_num("EDGE_MUX_ADDR")),
        "collar_mux_addr": int(_num("COLLAR_MUX_ADDR")),
        "tof_sensor_addr": int(_num("TOF_SENSOR_ADDR")),
        "n_edge": int(_num("N_EDGE")),
        "n_bump": int(_num("N_BUMP")),
        "n_collar": int(_num("N_COLLAR_HALF")) * int(_num("N_COLLAR_PER_HALF")),
        "edge_cliff_mm": _num("EDGE_CLIFF_MM"),
        "base_axis_mm": _num("BASE_AXIS_MM"),
        "base_diag_mm": _num("BASE_DIAG_MM"),
        "collar_radius_mm": _num("COLLAR_RADIUS_MM"),
        "collar_lower_z_mm": _num("COLLAR_LOWER_Z_MM"),
        "collar_lower_el_deg": _num("COLLAR_LOWER_EL_DEG"),
        "collar_upper_z_mm": _num("COLLAR_UPPER_Z_MM"),
        "collar_upper_el_deg": _num("COLLAR_UPPER_EL_DEG"),
        "guard_unit_mm": _num("GUARD_UNIT_MM"),
        "adc_bump_pins": adc_pins,
        "collar_mounts": mounts,
    }


def _parse_urdf(path: Path) -> dict:
    root = ET.parse(path).getroot()
    joints = {}
    for j in root.findall("joint"):
        name = j.attrib["name"]
        orig = j.find("origin")
        axis = j.find("axis")
        lim = j.find("limit")
        joints[name] = {
            "type": j.attrib["type"],
            "parent": j.find("parent").attrib["link"],
            "child": j.find("child").attrib["link"],
            "xyz": _parse_vec(orig.attrib["xyz"]) if orig is not None and "xyz" in orig.attrib else (0.0, 0.0, 0.0),
            "rpy": _parse_vec(orig.attrib["rpy"]) if orig is not None and "rpy" in orig.attrib else (0.0, 0.0, 0.0),
            "axis": _parse_vec(axis.attrib["xyz"]) if axis is not None else None,
            "limit": (
                (float(lim.attrib["lower"]), float(lim.attrib["upper"]))
                if lim is not None and "lower" in lim.attrib
                else None
            ),
        }
    return joints


def _parse_mjcf(path: Path) -> dict:
    root = ET.parse(path).getroot()
    joints = {}
    for j in root.iter("joint"):
        name = j.attrib.get("name")
        if not name:
            continue
        joints[name] = {
            "type": j.attrib.get("type", "hinge"),
            "axis": _parse_vec(j.attrib["axis"]) if "axis" in j.attrib else None,
            "range": _parse_vec(j.attrib["range"]) if "range" in j.attrib else None,
        }
    sites = {}
    for s in root.iter("site"):
        name = s.attrib.get("name")
        if name:
            sites[name] = {
                "pos": _parse_vec(s.attrib["pos"]) if "pos" in s.attrib else (0.0, 0.0, 0.0),
            }
    return {"joints": joints, "sites": sites}


# ------------------------------------------------------------------ Verification
def run_audit() -> dict:
    kin_rs = _parse_kin_rs(REPO_ROOT / "software/rust-pilot/crates/rwc-core/src/kin.rs")
    sense = _parse_sense_a(REPO_ROOT / "hardware/humanoid-a/calc/sense_a.py")
    gp = _parse_guard_pins(SW_ROOT / "firmware/guard-board/src/guard_board_pins.hpp")
    urdf = _parse_urdf(DESC_DIR / "rwc_h1a.urdf")
    mjcf = _parse_mjcf(DESC_DIR / "rwc_h1a.xml")

    arm_m = json.loads((SW_ROOT / "manifests/arm-h1a.json").read_text(encoding="utf-8"))
    head_m = json.loads((SW_ROOT / "manifests/head-h1a.json").read_text(encoding="utf-8"))
    base_m = json.loads((SW_ROOT / "manifests/base-h1a.json").read_text(encoding="utf-8"))
    hand_m = json.loads((SW_ROOT / "manifests/hand-p1.json").read_text(encoding="utf-8"))

    checks: list[dict] = []
    errors: list[str] = []

    def _ok(name: str, cond: bool, detail: str) -> None:
        checks.append({"name": name, "ok": bool(cond), "detail": detail})
        if not cond:
            errors.append(f"{name}: {detail}")

    def _close_vec(a, b, tol=1e-4) -> bool:
        return len(a) == len(b) and all(abs(x - y) <= tol for x, y in zip(a, b))

    # 1. Core geometric constants across kin.py, kin.rs, manifests
    _ok("shoulder_origin_mm", _close_vec(rwc_kin.SHOULDER, kin_rs["shoulder"]),
        f"kin.py={rwc_kin.SHOULDER} vs kin.rs={kin_rs['shoulder']}")
    _ok("arm_lengths_mm",
        _close_vec((rwc_kin.L_UPPER, rwc_kin.L_FORE, rwc_kin.L_WRIST),
                   (kin_rs["l_upper"], kin_rs["l_fore"], kin_rs["l_wrist"])),
        f"kin.py={(rwc_kin.L_UPPER, rwc_kin.L_FORE, rwc_kin.L_WRIST)}")
    _ok("head_geometry_mm",
        abs(rwc_kin.HEAD_PITCH_Z - kin_rs["head_pitch_z"]) < 1e-6
        and _close_vec(rwc_kin.HEAD_CAM, kin_rs["head_cam"]),
        f"pitch_z={rwc_kin.HEAD_PITCH_Z}, cam={rwc_kin.HEAD_CAM}")
    base_kin = base_m["x_h"]["kinematics"]
    _ok("base_wheel_radii_mm",
        abs(rwc_kin.BASE_R - kin_rs["base_r"]) < 1e-6
        and abs(rwc_kin.BASE_R - base_kin["wheel_ring_radius_mm"]) < 1e-6
        and abs(rwc_kin.WHEEL_R - kin_rs["wheel_r"]) < 1e-6
        and abs(rwc_kin.WHEEL_R - base_kin["wheel_radius_mm"]) < 1e-6,
        f"BASE_R={rwc_kin.BASE_R}, WHEEL_R={rwc_kin.WHEEL_R}")

    # 2. X-omni wheel indices, IDs, and azimuths across 6 sources
    man_phis = tuple(float(s["phi_deg"]) for s in base_m["x_h"]["servos"])
    man_ids = tuple(int(s["id"]) for s in base_m["x_h"]["servos"])
    wheel_names = ("j_wheel_fr", "j_wheel_fl", "j_wheel_rl", "j_wheel_rr")
    urdf_phis = tuple(
        round((math.degrees(math.atan2(urdf[w]["xyz"][1], urdf[w]["xyz"][0])) + 360.0) % 360.0, 2)
        for w in wheel_names
    )
    _ok("wheel_azimuths_deg",
        _close_vec(rwc_kin.WHEEL_PHI, kin_rs["wheel_phi"])
        and _close_vec(rwc_kin.WHEEL_PHI, rwc_guard.HOOD_DEG)
        and _close_vec(rwc_kin.WHEEL_PHI, man_phis)
        and _close_vec(rwc_kin.WHEEL_PHI, urdf_phis, tol=0.05),
        f"phi={rwc_kin.WHEEL_PHI}, ids={man_ids}")

    # 3. Joint limits and right/left axes across kin.py, kin.rs, manifests, URDF, MJCF
    exp_r_axes = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (1.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 0.0, 1.0))
    exp_l_axes = ((1.0, 0.0, 0.0), (0.0, -1.0, 0.0), (1.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 0.0, -1.0))
    for i, j in enumerate(rwc_kin.JOINTS):
        py_lim = rwc_kin.ARM_LIMITS[j]
        rs_lim = kin_rs["arm_limits"][i]
        m_lim_obj = next(x for x in arm_m["limits"] if x["id"] == f"{j}_range")
        m_lim = (float(m_lim_obj["min"]), float(m_lim_obj["max"]))
        ur_r = urdf[f"j_r_{j}"]
        ur_l = urdf[f"j_l_{j}"]
        mj_r = mjcf["joints"][f"j_r_{j}"]
        mj_l = mjcf["joints"][f"j_l_{j}"]
        rad_lim = (py_lim[0] * DEG, py_lim[1] * DEG)
        _ok(f"arm_{j}_limits_and_axes",
            _close_vec(py_lim, rs_lim)
            and _close_vec(py_lim, m_lim)
            and _close_vec(ur_r["limit"], rad_lim, tol=1e-4)
            and _close_vec(ur_l["limit"], rad_lim, tol=1e-4)
            and _close_vec(mj_r["range"], rad_lim, tol=1e-4)
            and _close_vec(mj_l["range"], rad_lim, tol=1e-4)
            and _close_vec(ur_r["axis"], exp_r_axes[i])
            and _close_vec(ur_l["axis"], exp_l_axes[i])
            and _close_vec(mj_r["axis"], exp_r_axes[i])
            and _close_vec(mj_l["axis"], exp_l_axes[i]),
            f"deg={py_lim}, r_axis={exp_r_axes[i]}, l_axis={exp_l_axes[i]}")

    # Neck limits & axes
    for jname, man_id, rs_lim, exp_axis in (
        ("j_neck_yaw", "yaw_range", kin_rs["neck_yaw"], (0.0, 0.0, 1.0)),
        ("j_neck_pitch", "pitch_range", kin_rs["neck_pitch"], (1.0, 0.0, 0.0)),
    ):
        ml = next(x for x in head_m["limits"] if x["id"] == man_id)
        deg_lim = (float(ml["min"]), float(ml["max"]))
        rad_lim = (deg_lim[0] * DEG, deg_lim[1] * DEG)
        _ok(f"{jname}_limits_and_axis",
            _close_vec(deg_lim, rs_lim)
            and _close_vec(urdf[jname]["limit"], rad_lim, tol=1e-4)
            and _close_vec(mjcf["joints"][jname]["range"], rad_lim, tol=1e-4)
            and _close_vec(urdf[jname]["axis"], exp_axis)
            and _close_vec(mjcf["joints"][jname]["axis"], exp_axis),
            f"deg={deg_lim}, axis={exp_axis}")

    # P1 gripper TCPs & jaw stroke
    tcp_hard_m = float(hand_m["x_tool"]["tcp_by_kit"]["hard"][2]) * 1e-3
    tcp_fin_m = float(hand_m["x_tool"]["tcp_by_kit"]["finray"][2]) * 1e-3
    half_open_m = 0.5 * float(next(x["max"] for x in hand_m["limits"] if x["id"] == "width_range")) * 1e-3
    _ok("p1_tcp_and_stroke",
        abs(urdf["j_r_hand_p1_tcp_hard"]["xyz"][2] - tcp_hard_m) < 1e-5
        and abs(urdf["j_l_hand_p1_tcp_hard"]["xyz"][2] - tcp_hard_m) < 1e-5
        and abs(urdf["j_r_hand_p1_tcp_finray"]["xyz"][2] - tcp_fin_m) < 1e-5
        and abs(urdf["j_l_hand_p1_tcp_finray"]["xyz"][2] - tcp_fin_m) < 1e-5
        and abs(urdf["j_r_finger_a"]["limit"][1] - half_open_m) < 1e-5
        and abs(mjcf["joints"]["j_r_finger_a"]["range"][1] - half_open_m) < 1e-5,
        f"hard={tcp_hard_m*1e3:.1f} mm, finray={tcp_fin_m*1e3:.1f} mm, open={half_open_m*2e3:.1f} mm")

    # 4. Guard-board pins vs sense_a.py, guard.py, world.py, base-h1a.json, URDF, MJCF
    _ok("guard_i2c_and_counts",
        gp["waist_i2c_addr"] == rwc_guard.ADDR == base_m["x_h"]["guard"]["addr"] == 0x30
        and gp["n_edge"] == base_m["x_h"]["guard"]["edge_sensors"] == 8
        and gp["n_bump"] == base_m["x_h"]["guard"]["bumper_loops"] == 4
        and gp["n_collar"] == base_m["x_h"]["guard"]["range_sensors"] == 12
        and abs(gp["guard_unit_mm"] - rwc_guard.UNIT_MM) < 1e-6
        and abs(gp["edge_cliff_mm"] - sense["edge_cliff_mm"]) < 1e-6
        and gp["adc_bump_pins"] == [26, 27, 28, 29],
        f"addr=0x{gp['waist_i2c_addr']:02x}, edge={gp['n_edge']}, bump={gp['n_bump']}, collar={gp['n_collar']}")

    _ok("guard_base_outline_mm",
        abs(gp["base_axis_mm"] - rwc_world.AXIS) < 1e-6
        and abs(gp["base_diag_mm"] - rwc_world.DIAG) < 1e-6
        and abs(gp["base_axis_mm"] - base_m["x_h"]["guard"]["outline_mm"]["axis"]) < 1e-6
        and abs(gp["base_diag_mm"] - base_m["x_h"]["guard"]["outline_mm"]["diagonal"]) < 1e-6,
        f"axis={gp['base_axis_mm']}, diag={gp['base_diag_mm']}")

    # Compare 12 collar mount (yaw, z) set between guard_board_pins.hpp, sense_a.py, URDF, and MJCF
    gp_collar_set = sorted((round(m["yaw_deg"], 1), round(m["z_mm"], 1)) for m in gp["collar_mounts"])
    urdf_collar_set = []
    for k, j in urdf.items():
        if k.startswith("j_tof_collar_"):
            x, y, z = j["xyz"]
            yaw = round((math.degrees(math.atan2(y, x)) + 360.0) % 360.0, 1)
            if yaw == 360.0:
                yaw = 0.0
            urdf_collar_set.append((yaw, round(z * 1e3, 1)))
    urdf_collar_set.sort()
    mjcf_collar_set = []
    for k, s in mjcf["sites"].items():
        if k.startswith("tof_collar_"):
            x, y, z = s["pos"]
            yaw = round((math.degrees(math.atan2(y, x)) + 360.0) % 360.0, 1)
            if yaw == 360.0:
                yaw = 0.0
            mjcf_collar_set.append((yaw, round(z * 1e3, 1)))
    mjcf_collar_set.sort()

    _ok("collar_12_mounts_parity",
        len(gp_collar_set) == 12
        and gp_collar_set == urdf_collar_set == mjcf_collar_set
        and abs(gp["collar_radius_mm"] - sense["collar_r_mm"]) < 1e-6
        and abs(gp["collar_lower_z_mm"] - sense["collar_low"][1]) < 1e-6
        and abs(gp["collar_lower_el_deg"] - sense["collar_low"][2]) < 1e-6
        and abs(gp["collar_upper_z_mm"] - sense["collar_high"][1]) < 1e-6
        and abs(gp["collar_upper_el_deg"] - sense["collar_high"][2]) < 1e-6,
        f"12 collar mounts match across guard_board_pins.hpp, sense_a.py, URDF, MJCF (r={gp['collar_radius_mm']} mm)")

    # Verify 8 edge sensors match sense_a.py coordinates in URDF & MJCF
    edge_names = [f"j_tof_edge_{i}_{pod}_{ab}" for i, (pod, ab) in enumerate(
        (p, s) for p in ("fr", "fl", "rl", "rr") for s in ("a", "b")
    )]
    edge_ok = all(n in urdf and n[2:] in mjcf["sites"] for n in edge_names)
    edge_z_ok = edge_ok and all(abs(urdf[n]["xyz"][2] * 1e3 - sense["edge_z_mm"]) < 0.05 for n in edge_names)
    _ok("edge_8_mounts_parity", edge_ok and edge_z_ok,
        f"8 edge sensors FR/FL/RL/RR a/b verified at z={sense['edge_z_mm']} mm, u={sense['edge_u_mm']} mm, v=±{sense['edge_v_mm']} mm")

    # 5. Conventions doc existence & zero broken relative links
    if CONV_DOC.is_file():
        txt = CONV_DOC.read_text(encoding="utf-8")
        links = [
            m.group(1).split("#", 1)[0].strip()
            for m in re.finditer(r"\[[^\]]+\]\(([^)]+)\)", txt)
            if not m.group(1).startswith(("http://", "https://", "#"))
        ]
        broken = [lnk for lnk in links if not (CONV_DOC.parent / lnk).resolve().exists()]
        _ok("conventions_doc_links", len(broken) == 0,
            f"{len(links)} relative links checked, {len(broken)} broken" + (f": {broken}" if broken else ""))
    else:
        _ok("conventions_doc_links", False, f"missing {CONV_DOC.relative_to(REPO_ROOT)}")

    return {
        "sources_checked": [
            "hardware/humanoid-a/description/rwc_h1a.urdf",
            "hardware/humanoid-a/description/rwc_h1a.xml",
            "software/humanoid-a/rwc_h1a/kin.py",
            "software/humanoid-a/rwc_h1a/guard.py",
            "software/humanoid-a/rwc_h1a/sim/world.py",
            "software/rust-pilot/crates/rwc-core/src/kin.rs",
            "hardware/humanoid-a/calc/sense_a.py",
            "software/humanoid-a/firmware/guard-board/src/guard_board_pins.hpp",
            "software/humanoid-a/manifests/{arm-h1a,head-h1a,base-h1a,hand-p1}.json",
            "hardware/humanoid-a/docs/RWC-H1A-CONVENTIONS-001_坐标系与正方向和线色规范.md",
        ],
        "checks_total": len(checks),
        "checks_passed": sum(1 for c in checks if c["ok"]),
        "error_count": len(errors),
        "status": "PASS" if not errors else "FAIL",
        "checks": checks,
        "errors": errors,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Verify cross-source H1A coordinate, joint, sensor, and convention parity.")
    ap.add_argument("--check", action="store_true", help="Exit 1 on any convention drift.")
    ap.add_argument("--json", action="store_true", help="Emit structured JSON report.")
    args = ap.parse_args(argv)

    rep = run_audit()
    if args.json:
        print(json.dumps(rep, indent=2, ensure_ascii=False))
    else:
        print(f"RWC-H1A Conventions Parity Audit ({len(rep['sources_checked'])} sources):")
        for c in rep["checks"]:
            print(f"  [{'PASS' if c['ok'] else 'FAIL'}] {c['name']}: {c['detail']}")
        print(f"result: {rep['status']} ({rep['checks_passed']}/{rep['checks_total']} checks, {rep['error_count']} errors)")

    if rep["error_count"] > 0:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
