"""Automated verifier for RWC-H1A URDF + MuJoCo MJCF + 4-way cross-language geometry parity.

Pure Python standard library only (optionally runs real `mujoco.MjModel.from_xml_path` if `mujoco`
is installed in the active Python environment, reporting honestly when skipped).

Checks:
  1. XML syntax, tree connectivity (single root, zero orphan links, zero cycles), and referential
     integrity across joints, actuators, equality constraints, contact pairs, sensors, and keyframes.
  2. Physical validity: positive masses, exact robot mass sum vs calc-results.json (10.042 kg),
     strictly positive definite principal inertias (triangle inequality), rest-pose COM parity.
  3. 4-way geometry & limit parity against:
       - software/humanoid-a/rwc_h1a/kin.py (+ 500 random right/left FK tests < 1e-3 mm!)
       - software/rust-pilot/crates/rwc-core/src/kin.rs
       - software/humanoid-a/firmware/h-core/src/{core.cpp,manifest_tables.hpp}
       - hardware/humanoid-a/calc/{sense_a.py,calc-results.json}
  4. URDF <-> MJCF exact structural & numerical consistency.
  5. Bit-for-bit determinism (fresh generation into temp dir matches committed SHA-256).
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import math
import random
import re
import sys
import tempfile
from pathlib import Path
from xml.etree import ElementTree as ET

sys.dont_write_bytecode = True

DESC_DIR = Path(__file__).resolve().parent
REPO_ROOT = DESC_DIR.parents[2]
SW_ROOT = REPO_ROOT / "software" / "humanoid-a"
if str(SW_ROOT) not in sys.path:
    sys.path.insert(0, str(SW_ROOT))
if str(DESC_DIR) not in sys.path:
    sys.path.insert(0, str(DESC_DIR))

import generate_description as gen  # noqa: E402
from rwc_h1a import guard as rwc_guard  # noqa: E402
from rwc_h1a import kin as rwc_kin  # noqa: E402

DEG = math.pi / 180.0
RAD_TO_DEG = 180.0 / math.pi


# ------------------------------------------------------------------ Rigid-Body Transform Math
def _mat_mul(a, b):
    return [[sum(a[i][k] * b[k][j] for k in range(4)) for j in range(4)] for i in range(4)]


def _mat_ident():
    return [[1.0 if i == j else 0.0 for j in range(4)] for i in range(4)]


def _rpy_to_mat(roll: float, pitch: float, yaw: float):
    cr, sr = math.cos(roll), math.sin(roll)
    cp, sp = math.cos(pitch), math.sin(pitch)
    cy, sy = math.cos(yaw), math.sin(yaw)
    return [
        [cy * cp, cy * sp * sr - sy * cr, cy * sp * cr + sy * sr, 0.0],
        [sy * cp, sy * sp * sr + cy * cr, sy * sp * cr - cy * sr, 0.0],
        [-sp, cp * sr, cp * cr, 0.0],
        [0.0, 0.0, 0.0, 1.0],
    ]


def _quat_to_mat(w: float, x: float, y: float, z: float):
    return [
        [1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y), 0.0],
        [2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x), 0.0],
        [2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y), 0.0],
        [0.0, 0.0, 0.0, 1.0],
    ]


def _tf(xyz, rot_m):
    m = [row[:] for row in rot_m]
    m[0][3], m[1][3], m[2][3] = xyz[0], xyz[1], xyz[2]
    return m


def _axis_angle_mat(axis, rad: float):
    ux, uy, uz = axis
    n = math.sqrt(ux * ux + uy * uy + uz * uz)
    ux, uy, uz = ux / n, uy / n, uz / n
    c, s, k = math.cos(rad), math.sin(rad), 1.0 - math.cos(rad)
    return [
        [c + ux * ux * k, ux * uy * k - uz * s, ux * uz * k + uy * s, 0.0],
        [uy * ux * k + uz * s, c + uy * uy * k, uy * uz * k - ux * s, 0.0],
        [uz * ux * k - uy * s, uz * uy * k + ux * s, c + uz * uz * k, 0.0],
        [0.0, 0.0, 0.0, 1.0],
    ]


def _trans_mat(axis, dist: float):
    m = _mat_ident()
    m[0][3], m[1][3], m[2][3] = axis[0] * dist, axis[1] * dist, axis[2] * dist
    return m


def _vec(s: str) -> tuple[float, ...]:
    return tuple(float(x) for x in s.strip().split())


def _apply(m, p):
    return (
        m[0][0] * p[0] + m[0][1] * p[1] + m[0][2] * p[2] + m[0][3],
        m[1][0] * p[0] + m[1][1] * p[1] + m[1][2] * p[2] + m[1][3],
        m[2][0] * p[0] + m[2][1] * p[1] + m[2][2] * p[2] + m[2][3],
    )


# ------------------------------------------------------------------ URDF Parser & FK
def _parse_urdf(path: Path) -> dict:
    tree = ET.parse(path)
    root = tree.getroot()
    if root.tag != "robot":
        raise AssertionError(f"Expected <robot>, got <{root.tag}>")
    links = {}
    for ln in root.findall("link"):
        name = ln.attrib["name"]
        if name in links:
            raise AssertionError(f"Duplicate URDF link {name}")
        ine = ln.find("inertial")
        info = {"mass": 0.0, "com": (0.0, 0.0, 0.0), "diag": None}
        if ine is not None:
            org = ine.find("origin")
            ms = ine.find("mass")
            it = ine.find("inertia")
            info["mass"] = float(ms.attrib["value"])
            info["com"] = _vec(org.attrib["xyz"]) if org is not None else (0.0, 0.0, 0.0)
            info["diag"] = (float(it.attrib["ixx"]), float(it.attrib["iyy"]), float(it.attrib["izz"]))
            for off in ("ixy", "ixz", "iyz"):
                if abs(float(it.attrib.get(off, "0"))) > 1e-12:
                    raise AssertionError(f"Unexpected off-diagonal inertia on {name}")
        links[name] = info

    joints = {}
    children = {}
    parents = {}
    for jn in root.findall("joint"):
        name = jn.attrib["name"]
        jtype = jn.attrib["type"]
        par = jn.find("parent").attrib["link"]
        ch = jn.find("child").attrib["link"]
        if par not in links or ch not in links:
            raise AssertionError(f"Joint {name} references unknown link ({par} -> {ch})")
        if ch in parents:
            raise AssertionError(f"Link {ch} has multiple parent joints")
        org = jn.find("origin")
        xyz = _vec(org.attrib.get("xyz", "0 0 0")) if org is not None else (0.0, 0.0, 0.0)
        rpy = _vec(org.attrib.get("rpy", "0 0 0")) if org is not None else (0.0, 0.0, 0.0)
        ax_el = jn.find("axis")
        axis = _vec(ax_el.attrib["xyz"]) if ax_el is not None else (1.0, 0.0, 0.0)
        lim_el = jn.find("limit")
        lim = None
        if lim_el is not None:
            lim = {
                "lower": float(lim_el.attrib["lower"]) if "lower" in lim_el.attrib else None,
                "upper": float(lim_el.attrib["upper"]) if "upper" in lim_el.attrib else None,
                "effort": float(lim_el.attrib["effort"]) if "effort" in lim_el.attrib else None,
                "velocity": float(lim_el.attrib["velocity"]) if "velocity" in lim_el.attrib else None,
            }
        joints[name] = {
            "type": jtype,
            "parent": par,
            "child": ch,
            "xyz": xyz,
            "rpy": rpy,
            "axis": axis,
            "limit": lim,
        }
        parents[ch] = name
        children.setdefault(par, []).append(name)

    roots = [ln for ln in links if ln not in parents]
    if len(roots) != 1:
        raise AssertionError(f"URDF must have exactly 1 root link, got {roots}")
    # DFS cycle & orphan check
    visited = set()

    def _dfs(ln: str):
        if ln in visited:
            raise AssertionError(f"Cycle detected at URDF link {ln}")
        visited.add(ln)
        for jname in children.get(ln, ()):
            _dfs(joints[jname]["child"])

    _dfs(roots[0])
    if len(visited) != len(links):
        raise AssertionError(f"Orphan URDF links: {sorted(set(links) - visited)}")

    return {"root": roots[0], "links": links, "joints": joints, "children": children}


def _urdf_fk(urdf: dict, q_map: dict[str, float]) -> dict[str, list[list[float]]]:
    frames = {urdf["root"]: _mat_ident()}

    def _walk(ln: str):
        base = frames[ln]
        for jname in urdf["children"].get(ln, ()):
            j = urdf["joints"][jname]
            t_org = _tf(j["xyz"], _rpy_to_mat(*j["rpy"]))
            q = q_map.get(jname, 0.0)
            if j["type"] in ("revolute", "continuous"):
                t_j = _axis_angle_mat(j["axis"], q)
            elif j["type"] == "prismatic":
                t_j = _trans_mat(j["axis"], q)
            else:
                t_j = _mat_ident()
            frames[j["child"]] = _mat_mul(_mat_mul(base, t_org), t_j)
            _walk(j["child"])

    _walk(urdf["root"])
    return frames


# ------------------------------------------------------------------ MJCF Parser & FK
def _parse_mjcf(path: Path) -> dict:
    tree = ET.parse(path)
    root = tree.getroot()
    if root.tag != "mujoco":
        raise AssertionError(f"Expected <mujoco>, got <{root.tag}>")
    wb = root.find("worldbody")
    if wb is None:
        raise AssertionError("MJCF missing <worldbody>")

    bodies = {}
    joints = {}
    sites = {}
    geoms = {}
    qpos_order = []  # (name, dim)

    def _walk_body(el: ET.Element, parent: str | None, in_robot: bool):
        bname = el.attrib["name"]
        if bname in bodies:
            raise AssertionError(f"Duplicate MJCF body {bname}")
        pos = _vec(el.attrib.get("pos", "0 0 0"))
        quat = _vec(el.attrib.get("quat", "1 0 0 0"))
        ine = el.find("inertial")
        info = {
            "parent": parent,
            "pos": pos,
            "quat": quat,
            "in_robot": in_robot,
            "mass": float(ine.attrib["mass"]) if ine is not None else 0.0,
            "com": _vec(ine.attrib.get("pos", "0 0 0")) if ine is not None else (0.0, 0.0, 0.0),
            "diag": _vec(ine.attrib["diaginertia"]) if ine is not None else None,
            "joints": [],
            "children": [],
        }
        for fj in el.findall("freejoint"):
            qpos_order.append((fj.attrib["name"], 7))
        for jn in el.findall("joint"):
            jname = jn.attrib["name"]
            cls = jn.attrib.get("class", "")
            jtype = "slide" if cls == "grip_joint" else "hinge"
            axis = _vec(jn.attrib.get("axis", "0 0 1"))
            rng = _vec(jn.attrib["range"]) if "range" in jn.attrib else None
            joints[jname] = {"body": bname, "type": jtype, "axis": axis, "range": rng, "in_robot": in_robot}
            info["joints"].append(jname)
            qpos_order.append((jname, 1))
        for st in el.findall("site"):
            sname = st.attrib["name"]
            sites[sname] = {
                "body": bname,
                "pos": _vec(st.attrib.get("pos", "0 0 0")),
                "quat": _vec(st.attrib.get("quat", "1 0 0 0")),
            }
        for gm in el.findall("geom"):
            if "name" in gm.attrib:
                geoms[gm.attrib["name"]] = bname
        bodies[bname] = info
        if parent is not None:
            bodies[parent]["children"].append(bname)
        for ch in el.findall("body"):
            _walk_body(ch, bname, in_robot)

    for gm in wb.findall("geom"):
        if "name" in gm.attrib:
            geoms[gm.attrib["name"]] = "world"
    for b in wb.findall("body"):
        _walk_body(b, None, b.attrib["name"] == "base_link")

    # Validate referential integrity: equality, contact, actuator, sensor, keyframe
    actuators = {}
    act_el = root.find("actuator")
    if act_el is not None:
        for a in act_el:
            aname = a.attrib["name"]
            jname = a.attrib["joint"]
            if jname not in joints:
                raise AssertionError(f"MJCF actuator {aname} references missing joint {jname}")
            actuators[aname] = {
                "tag": a.tag,
                "joint": jname,
                "ctrlrange": _vec(a.attrib["ctrlrange"]) if "ctrlrange" in a.attrib else None,
                "forcerange": _vec(a.attrib["forcerange"]) if "forcerange" in a.attrib else None,
            }

    eq_el = root.find("equality")
    if eq_el is not None:
        for e in eq_el.findall("joint"):
            for attr in ("joint1", "joint2"):
                if e.attrib[attr] not in joints:
                    raise AssertionError(f"MJCF equality references missing joint {e.attrib[attr]}")

    cnt_el = root.find("contact")
    if cnt_el is not None:
        for ex in cnt_el.findall("exclude"):
            for attr in ("body1", "body2"):
                if ex.attrib[attr] not in bodies:
                    raise AssertionError(f"MJCF exclude references missing body {ex.attrib[attr]}")
        for pr in cnt_el.findall("pair"):
            for attr in ("geom1", "geom2"):
                if pr.attrib[attr] not in geoms:
                    raise AssertionError(f"MJCF contact pair references missing geom {pr.attrib[attr]}")

    sens_el = root.find("sensor")
    sensors = []
    if sens_el is not None:
        for s in sens_el:
            sensors.append((s.tag, s.attrib["name"]))
            if "site" in s.attrib and s.attrib["site"] not in sites:
                raise AssertionError(f"MJCF sensor {s.attrib['name']} missing site {s.attrib['site']}")
            if "objname" in s.attrib and s.attrib.get("objtype") == "site" and s.attrib["objname"] not in sites:
                raise AssertionError(f"MJCF sensor {s.attrib['name']} missing site {s.attrib['objname']}")
            if "joint" in s.attrib and s.attrib["joint"] not in joints:
                raise AssertionError(f"MJCF sensor {s.attrib['name']} missing joint {s.attrib['joint']}")
            if "actuator" in s.attrib and s.attrib["actuator"] not in actuators:
                raise AssertionError(f"MJCF sensor {s.attrib['name']} missing actuator {s.attrib['actuator']}")

    nq = sum(dim for _, dim in qpos_order)
    nu = len(actuators)
    kf_el = root.find("keyframe")
    keyframes = []
    if kf_el is not None:
        for k in kf_el.findall("key"):
            qp = _vec(k.attrib["qpos"])
            ct = _vec(k.attrib["ctrl"])
            if len(qp) != nq:
                raise AssertionError(f"Keyframe {k.attrib['name']} qpos len {len(qp)} != nq {nq}")
            if len(ct) != nu:
                raise AssertionError(f"Keyframe {k.attrib['name']} ctrl len {len(ct)} != nu {nu}")
            keyframes.append(k.attrib["name"])

    return {
        "bodies": bodies,
        "joints": joints,
        "sites": sites,
        "geoms": geoms,
        "actuators": actuators,
        "sensors": sensors,
        "keyframes": keyframes,
        "nq": nq,
        "nu": nu,
    }


def _mjcf_fk(mjcf: dict, q_map: dict[str, float]) -> dict[str, list[list[float]]]:
    frames = {}

    def _walk(bname: str, parent_m):
        b = mjcf["bodies"][bname]
        m = _mat_mul(parent_m, _tf(b["pos"], _quat_to_mat(*b["quat"])))
        for jname in b["joints"]:
            j = mjcf["joints"][jname]
            q = q_map.get(jname, 0.0)
            if j["type"] == "hinge":
                m = _mat_mul(m, _axis_angle_mat(j["axis"], q))
            else:
                m = _mat_mul(m, _trans_mat(j["axis"], q))
        frames[bname] = m
        for ch in b["children"]:
            _walk(ch, m)

    _walk("base_link", _mat_ident())
    return frames


# ------------------------------------------------------------------ Cross-Language Parsers
def _parse_rust_kin(path: Path) -> dict:
    txt = path.read_text(encoding="utf-8")

    def _f(name: str) -> float:
        m = re.search(rf"pub const {name}:\s*f64\s*=\s*([-0-9.]+);", txt)
        if not m:
            raise AssertionError(f"Missing {name} in kin.rs")
        return float(m.group(1))

    def _arr(name: str, n: int) -> tuple[float, ...]:
        m = re.search(rf"pub const {name}:\s*\[f64;\s*{n}\]\s*=\s*\[([^\]]+)\];", txt)
        if not m:
            raise AssertionError(f"Missing {name} in kin.rs")
        return tuple(float(x.strip()) for x in m.group(1).split(",") if x.strip())

    def _pair(name: str) -> tuple[float, float]:
        m = re.search(rf"pub const {name}:\s*\(f64,\s*f64\)\s*=\s*\(([-0-9.]+),\s*([-0-9.]+)\);", txt)
        if not m:
            raise AssertionError(f"Missing {name} in kin.rs")
        return (float(m.group(1)), float(m.group(2)))

    m_lim = re.search(r"pub const ARM_LIMITS:\s*\[\(f64,\s*f64\);\s*5\]\s*=\s*\[([^\]]+)\];", txt, re.S)
    if not m_lim:
        raise AssertionError("Missing ARM_LIMITS in kin.rs")
    arm_lims = [(float(a), float(b)) for a, b in re.findall(r"\(([-0-9.]+),\s*([-0-9.]+)\)", m_lim.group(1))]
    if len(arm_lims) != 5:
        raise AssertionError(f"Expected 5 ARM_LIMITS in kin.rs, got {len(arm_lims)}")

    return {
        "SHOULDER": _arr("SHOULDER", 3),
        "L_UPPER": _f("L_UPPER"),
        "L_FORE": _f("L_FORE"),
        "L_WRIST": _f("L_WRIST"),
        "HEAD_PITCH_Z": _f("HEAD_PITCH_Z"),
        "HEAD_CAM": _arr("HEAD_CAM", 3),
        "BASE_R": _f("BASE_R"),
        "WHEEL_R": _f("WHEEL_R"),
        "WHEEL_PHI": _arr("WHEEL_PHI", 4),
        "ARM_LIMITS": arm_lims,
        "NECK_YAW_LIMIT": _pair("NECK_YAW_LIMIT"),
        "NECK_PITCH_LIMIT": _pair("NECK_PITCH_LIMIT"),
    }


def _parse_hcore_cpp(core_cpp: Path, tables_hpp: Path) -> dict:
    c_txt = core_cpp.read_text(encoding="utf-8")
    t_txt = tables_hpp.read_text(encoding="utf-8")
    m = re.search(r"BASE_R\s*=\s*([0-9.]+)f?,\s*WHEEL_R\s*=\s*([0-9.]+)f?,\s*OPEN_MM\s*=\s*([0-9.]+)f?", c_txt)
    if not m:
        raise AssertionError("Missing BASE_R/WHEEL_R/OPEN_MM in core.cpp")
    ranges = {}
    for key in ("s1_range", "s2_range", "s3_range", "s4_range", "s5_range", "yaw_range", "pitch_range", "width_range"):
        mr = re.search(rf'"{key}",\s*([-0-9.]+),\s*([-0-9.]+),', t_txt)
        if not mr:
            raise AssertionError(f"Missing {key} in manifest_tables.hpp")
        ranges[key] = (float(mr.group(1)), float(mr.group(2)))
    return {
        "BASE_R": float(m.group(1)),
        "WHEEL_R": float(m.group(2)),
        "OPEN_MM": float(m.group(3)),
        "ranges": ranges,
    }


# ------------------------------------------------------------------ Verification Entrypoint
def _check_inertia(name: str, mass: float, diag: tuple[float, float, float]) -> None:
    if mass <= 0.0:
        raise AssertionError(f"Non-positive mass on {name}: {mass}")
    ixx, iyy, izz = diag
    if min(ixx, iyy, izz) <= 0.0:
        raise AssertionError(f"Non-positive inertia on {name}: {diag}")
    eps = 1e-12
    if ixx + iyy + eps < izz or iyy + izz + eps < ixx or izz + ixx + eps < iyy:
        raise AssertionError(f"Triangle inequality violated on {name}: {diag}")


def verify() -> int:
    urdf_path = DESC_DIR / "rwc_h1a.urdf"
    mjcf_path = DESC_DIR / "rwc_h1a.xml"
    urdf = _parse_urdf(urdf_path)
    mjcf = _parse_mjcf(mjcf_path)
    calc = json.loads((REPO_ROOT / "hardware/humanoid-a/calc/calc-results.json").read_text(encoding="utf-8"))
    rust_kin = _parse_rust_kin(REPO_ROOT / "software/rust-pilot/crates/rwc-core/src/kin.rs")
    hcore = _parse_hcore_cpp(
        SW_ROOT / "firmware/h-core/src/core.cpp",
        SW_ROOT / "firmware/h-core/src/manifest_tables.hpp",
    )
    sense = gen._parse_sense_a(REPO_ROOT / "hardware/humanoid-a/calc/sense_a.py")

    # 1. Mass & Inertia checks (URDF & MJCF)
    expected_mass_kg = calc["poses"]["rest"]["mass_g"] / 1000.0
    urdf_mass = 0.0
    for lname, info in urdf["links"].items():
        if info["diag"] is not None:
            _check_inertia(f"URDF:{lname}", info["mass"], info["diag"])
            urdf_mass += info["mass"]
    mjcf_robot_mass = 0.0
    for bname, info in mjcf["bodies"].items():
        if info["diag"] is not None:
            _check_inertia(f"MJCF:{bname}", info["mass"], info["diag"])
            if info["in_robot"]:
                mjcf_robot_mass += info["mass"]
    assert abs(urdf_mass - expected_mass_kg) < 1e-6, f"URDF mass {urdf_mass} != {expected_mass_kg}"
    assert abs(mjcf_robot_mass - expected_mass_kg) < 1e-6, f"MJCF robot mass {mjcf_robot_mass} != {expected_mass_kg}"

    # 2. Rest-pose COM check against calc-results.json poses.rest.cog_mm
    rest_q_map = {}
    for side in ("r", "l"):
        for idx, deg in enumerate(rwc_kin.POSES["rest"], 1):
            rest_q_map[f"j_{side}_s{idx}"] = deg * DEG
    urdf_rest = _urdf_fk(urdf, rest_q_map)
    cx = cy = cz = 0.0
    for lname, info in urdf["links"].items():
        if info["mass"] > 0.0:
            p = _apply(urdf_rest[lname], info["com"])
            cx += info["mass"] * p[0]
            cy += info["mass"] * p[1]
            cz += info["mass"] * p[2]
    rest_com_mm = (cx / urdf_mass * 1000.0, cy / urdf_mass * 1000.0, cz / urdf_mass * 1000.0)
    exp_cog_mm = tuple(calc["poses"]["rest"]["cog_mm"])
    com_err_mm = math.sqrt(sum((a - b) ** 2 for a, b in zip(rest_com_mm, exp_cog_mm)))
    assert com_err_mm < 1.0, f"Rest COM {rest_com_mm} vs calc {exp_cog_mm} (err={com_err_mm:.3f} mm)"

    # 3. 4-Way Constant & Limit Parity (URDF + MJCF + kin.py + kin.rs + h-core + sense_a.py)
    assert tuple(rwc_kin.SHOULDER) == rust_kin["SHOULDER"]
    assert rwc_kin.L_UPPER == rust_kin["L_UPPER"]
    assert rwc_kin.L_FORE == rust_kin["L_FORE"]
    assert rwc_kin.L_WRIST == rust_kin["L_WRIST"]
    assert rwc_kin.HEAD_PITCH_Z == rust_kin["HEAD_PITCH_Z"]
    assert tuple(rwc_kin.HEAD_CAM) == rust_kin["HEAD_CAM"]
    assert rwc_kin.BASE_R == rust_kin["BASE_R"] == hcore["BASE_R"] == rwc_guard.BASE_R
    assert rwc_kin.WHEEL_R == rust_kin["WHEEL_R"] == hcore["WHEEL_R"]
    assert tuple(rwc_kin.WHEEL_PHI) == rust_kin["WHEEL_PHI"]

    # Verify URDF & MJCF joint limits against kin.rs & h-core manifest_tables.hpp
    for side in ("r", "l"):
        for idx in range(5):
            jname = f"j_{side}_s{idx + 1}"
            lo_deg, hi_deg = rust_kin["ARM_LIMITS"][idx]
            assert (lo_deg, hi_deg) == hcore["ranges"][f"s{idx + 1}_range"]
            ul = urdf["joints"][jname]["limit"]
            ml = mjcf["joints"][jname]["range"]
            assert abs(ul["lower"] * RAD_TO_DEG - lo_deg) < 1e-3
            assert abs(ul["upper"] * RAD_TO_DEG - hi_deg) < 1e-3
            assert abs(ml[0] * RAD_TO_DEG - lo_deg) < 1e-3
            assert abs(ml[1] * RAD_TO_DEG - hi_deg) < 1e-3
        # Gripper range (0..28 mm per finger -> 56 mm total == OPEN_MM)
        ul_g = urdf["joints"][f"j_{side}_finger_a"]["limit"]
        ml_g = mjcf["joints"][f"j_{side}_finger_a"]["range"]
        assert abs(ul_g["upper"] * 2000.0 - hcore["OPEN_MM"]) < 1e-4
        assert abs(ml_g[1] * 2000.0 - hcore["OPEN_MM"]) < 1e-4

    for jname, lim_key, rs_key in (
        ("j_neck_yaw", "yaw_range", "NECK_YAW_LIMIT"),
        ("j_neck_pitch", "pitch_range", "NECK_PITCH_LIMIT"),
    ):
        lo_deg, hi_deg = rust_kin[rs_key]
        assert (lo_deg, hi_deg) == hcore["ranges"][lim_key]
        ul = urdf["joints"][jname]["limit"]
        ml = mjcf["joints"][jname]["range"]
        assert abs(ul["lower"] * RAD_TO_DEG - lo_deg) < 1e-3
        assert abs(ul["upper"] * RAD_TO_DEG - hi_deg) < 1e-3
        assert abs(ml[0] * RAD_TO_DEG - lo_deg) < 1e-3
        assert abs(ml[1] * RAD_TO_DEG - hi_deg) < 1e-3

    # Verify wheel positions, head camera position, and 20 ToF poses at zero pose
    urdf_zero = _urdf_fk(urdf, {})
    mjcf_zero = _mjcf_fk(mjcf, {})
    for wname, phi_deg in zip(("wheel_fr", "wheel_fl", "wheel_rl", "wheel_rr"), rwc_kin.WHEEL_PHI):
        phi = phi_deg * DEG
        exp_w = (rwc_kin.BASE_R * 1e-3 * math.cos(phi), rwc_kin.BASE_R * 1e-3 * math.sin(phi), rwc_kin.WHEEL_R * 1e-3)
        uw = _apply(urdf_zero[wname], (0.0, 0.0, 0.0))
        mw = _apply(mjcf_zero[wname], (0.0, 0.0, 0.0))
        assert max(abs(a - b) for a, b in zip(uw, exp_w)) < 1e-5
        assert max(abs(a - b) for a, b in zip(mw, exp_w)) < 1e-5

    exp_cam = (
        rwc_kin.HEAD_CAM[0] * 1e-3,
        rwc_kin.HEAD_CAM[1] * 1e-3,
        (rwc_kin.HEAD_PITCH_Z + rwc_kin.HEAD_CAM[2]) * 1e-3,
    )
    ucam = _apply(urdf_zero["head_camera_link"], (0.0, 0.0, 0.0))
    mcam = _apply(mjcf_zero["head_link"], mjcf["sites"]["head_camera_site"]["pos"])
    assert max(abs(a - b) for a, b in zip(ucam, exp_cam)) < 1e-5
    assert max(abs(a - b) for a, b in zip(mcam, exp_cam)) < 1e-5

    # Verify 12 collar + 8 edge ToF sensors exist in both URDF and MJCF & match sense_a.py
    collar_count = sum(1 for ln in urdf["links"] if ln.startswith("tof_collar_"))
    edge_count = sum(1 for ln in urdf["links"] if ln.startswith("tof_edge_"))
    assert collar_count == 12 and edge_count == 8
    for ln in urdf["links"]:
        if ln.startswith(("tof_collar_", "tof_edge_")):
            assert ln in mjcf["sites"], f"MJCF missing sensor site {ln}"
            up = _apply(urdf_zero[ln], (0.0, 0.0, 0.0))
            mp = mjcf["sites"][ln]["pos"]
            assert max(abs(a - b) for a, b in zip(up, mp)) < 1e-5
            if ln.startswith("tof_edge_"):
                # Check ground intersection landing distance matches sense_a.py (~276.34 mm)
                z_axis = (urdf_zero[ln][0][2], urdf_zero[ln][1][2], urdf_zero[ln][2][2])
                t_hit = -up[2] / z_axis[2]
                hx, hy = up[0] + t_hit * z_axis[0], up[1] + t_hit * z_axis[1]
                exp_u = (sense["sensor_u_mm"] + sense["sensor_z_mm"] * math.tan(sense["sensor_tilt_deg"] * DEG)) * 1e-3
                exp_r = math.hypot(exp_u, sense["sensor_v_mm"] * 1e-3)
                assert abs(math.hypot(hx, hy) - exp_r) < 5e-4

    # 4. 500 Random Forward-Kinematics Parity Checks (URDF & MJCF vs kin.py across BOTH arms!)
    rng = random.Random(20261223)
    max_pos_err_mm = 0.0
    max_ori_err_deg = 0.0
    for idx in range(500):
        side_str = "right" if idx % 2 == 0 else "left"
        s_tag = "r" if side_str == "right" else "l"
        q_deg = [rng.uniform(lo, hi) for lo, hi in rust_kin["ARM_LIMITS"]]
        q_map = {f"j_{s_tag}_s{k + 1}": q_deg[k] * DEG for k in range(5)}
        ref = rwc_kin.arm_chain(q_deg, side=side_str, tool_offset=108.5)
        uf = _urdf_fk(urdf, q_map)
        mf = _mjcf_fk(mjcf, q_map)
        u_tcp = tuple(v * 1000.0 for v in _apply(uf[f"{s_tag}_hand_p1_tcp_hard"], (0.0, 0.0, 0.0)))
        u_tz = (uf[f"{s_tag}_hand_p1_tcp_hard"][0][2], uf[f"{s_tag}_hand_p1_tcp_hard"][1][2], uf[f"{s_tag}_hand_p1_tcp_hard"][2][2])
        m_hb = mf[f"{s_tag}_hand_p1_base_link"]
        m_tcp = tuple(v * 1000.0 for v in _apply(m_hb, mjcf["sites"][f"{s_tag}_tcp_hard"]["pos"]))
        m_tz = (m_hb[0][2], m_hb[1][2], m_hb[2][2])
        for tcp, tz in ((u_tcp, u_tz), (m_tcp, m_tz)):
            pe = math.sqrt(sum((a - b) ** 2 for a, b in zip(tcp, ref["tcp"])))
            dot = max(-1.0, min(1.0, sum(a * b for a, b in zip(tz, ref["tool_z"]))))
            ae = math.degrees(math.acos(dot))
            max_pos_err_mm = max(max_pos_err_mm, pe)
            max_ori_err_deg = max(max_ori_err_deg, ae)
    assert max_pos_err_mm < 1e-3, f"FK position parity exceeded 1e-3 mm: {max_pos_err_mm}"
    assert max_ori_err_deg < 1e-4, f"FK orientation parity exceeded 1e-4 deg: {max_ori_err_deg}"

    # 5. Bit-for-bit determinism check
    with tempfile.TemporaryDirectory(prefix="rwc-desc-det-") as td:
        out1 = gen.generate(Path(td))
        out2 = gen.generate(Path(td))
        for key, disk_path in (("urdf", urdf_path), ("mjcf", mjcf_path)):
            h_disk = hashlib.sha256(disk_path.read_bytes()).hexdigest()
            h1 = hashlib.sha256(out1[key][1].encode("utf-8")).hexdigest()
            h2 = hashlib.sha256(out2[key][1].encode("utf-8")).hexdigest()
            assert h_disk == h1 == h2, f"Determinism / drift failure on {disk_path.name}"

    # 6. Optional real MuJoCo XML load check
    if importlib.util.find_spec("mujoco") is not None:
        import mujoco  # type: ignore

        model = mujoco.MjModel.from_xml_path(str(mjcf_path))
        data = mujoco.MjData(model)
        assert model.nq == mjcf["nq"] and model.nu == mjcf["nu"]
        for _ in range(100):
            mujoco.mj_step(model, data)
        assert all(math.isfinite(float(x)) for x in data.qpos)
        mujoco_status = f"PASS (loaded nq={model.nq} nu={model.nu}, 100 steps finite)"
    else:
        mujoco_status = "SKIP (mujoco package not installed in host Python)"

    moving_joints = sum(1 for j in urdf["joints"].values() if j["type"] != "fixed")
    print("verify_description summary:")
    print(f"  URDF: links={len(urdf['links'])} joints={len(urdf['joints'])} (moving={moving_joints}) mass={urdf_mass:.3f} kg")
    print(
        f"  MJCF: bodies={len(mjcf['bodies'])} robot_mass={mjcf_robot_mass:.3f} kg "
        f"actuators={mjcf['nu']} sensors={len(mjcf['sensors'])} keyframes={len(mjcf['keyframes'])} nq={mjcf['nq']}"
    )
    print(f"  COM @ rest: ({rest_com_mm[0]:.2f}, {rest_com_mm[1]:.2f}, {rest_com_mm[2]:.2f}) mm vs calc {exp_cog_mm} mm (err={com_err_mm:.3f} mm)")
    print(f"  4-way parity (kin.py / kin.rs / h-core / sense_a.py): 500 random R/L FK max_pos_err={max_pos_err_mm:.6f} mm max_ori_err={max_ori_err_deg:.6f} deg")
    print(f"  ToF frames: collar={collar_count} edge={edge_count} (total=20, verified vs sense_a.py)")
    print(f"  Determinism: bit-identical SHA-256 on URDF & MJCF; MuJoCo live load: {mujoco_status}")
    print("  result: PASS (0 errors)")
    return 0


if __name__ == "__main__":
    sys.exit(verify())
