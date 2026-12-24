"""Automated verifier for RWC-H1A URDF + MuJoCo Menagerie MJCF + 4-way cross-language geometry parity.

Pure Python standard library only (optionally runs real `mujoco.MjModel.from_xml_path` + 0.1 s Halton
control-noise zero-warning stability smoke if `mujoco` is installed, reporting honestly when skipped;
pass `--mujoco-smoke` to require live MuJoCo execution).

Checks:
  1. XML syntax, recursive `<include>` resolution, tree connectivity (single root, zero orphan links,
     zero cycles), and referential integrity across bodies, joints, sites, geoms, materials, classes,
     actuators, equality constraints, contact exclusions/pairs, sensors, and keyframes.
  2. MuJoCo Menagerie compliance:
       - `rwc_h1a.xml`: pure robot XML (`0` `<light>`, `0` floor/table/props, `0` `<keyframe>`),
         `<compiler autolimits="true"/>`, `<option cone="elliptic" impratio="10"/>`, explicit
         `visual` (group 2, contype=0/conaffinity=0) vs `collision` (group 3, condim=3) vs
         `collision_gripper` (group 3, condim=6, solref="0.01 1", priority=1) separation.
       - `scene.xml` (`nq=27, nu=18`) & `scene_tabletop.xml` (`nq=48, nu=18`): `<include file="rwc_h1a.xml"/>`,
         studio lighting/floor, contact pair sanity, keyframe limit bounds & unit quaternions,
         tabletop cube flush contact & non-overlap clearances.
       - Menagerie packaging: verbatim `CERN-OHL-W-2.0` `LICENSE`, `CHANGELOG.md`, `README.md`.
  3. Physical validity: positive masses, exact robot mass sum vs calc-results.json (10.042 kg),
     strictly positive definite principal inertias (triangle inequality), rest-pose COM parity.
  4. 4-way geometry & limit parity against:
       - software/humanoid-a/rwc_h1a/kin.py (+ 500 random right/left FK tests < 1e-3 mm!)
       - software/rust-pilot/crates/rwc-core/src/kin.rs
       - software/humanoid-a/firmware/h-core/src/{core.cpp,manifest_tables.hpp}
       - hardware/humanoid-a/calc/{sense_a.py,calc-results.json}
  5. Bit-for-bit determinism across all 4 generated files (urdf, rwc_h1a.xml, scene.xml, scene_tabletop.xml).
  6. Optional (or `--mujoco-smoke` required) real MuJoCo load & 0.1 s Halton stability gate.
"""
from __future__ import annotations

import argparse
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

_PRIMES = (
    2, 3, 5, 7, 11, 13, 17, 19, 23, 29,
    31, 37, 41, 43, 47, 53, 59, 61, 67, 71,
    73, 79, 83, 89, 97, 101, 103, 107, 109, 113,
)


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


# ------------------------------------------------------------------ MJCF Parser (with <include>) & FK
def _load_mjcf_roots(path: Path, seen: set[Path] | None = None) -> tuple[list[ET.Element], list[str]]:
    """Load an MJCF XML and recursively splice any `<include file="..."/>` in MuJoCo order."""
    real = path.resolve()
    seen = set() if seen is None else set(seen)
    if real in seen:
        raise AssertionError(f"Cyclic MJCF <include> detected at {path}")
    seen.add(real)
    root = ET.parse(real).getroot()
    if root.tag != "mujoco":
        raise AssertionError(f"{path.name}: expected <mujoco>, got <{root.tag}>")

    ordered_roots: list[ET.Element] = []
    direct_includes: list[str] = []
    for inc in root.findall("include"):
        rel = inc.attrib.get("file", "")
        if not rel:
            raise AssertionError(f"{path.name}: <include> missing file attribute")
        inc_path = (real.parent / rel).resolve()
        if not inc_path.is_file():
            raise AssertionError(f"{path.name}: <include file='{rel}'> target not found ({inc_path})")
        direct_includes.append(rel)
        sub_roots, _ = _load_mjcf_roots(inc_path, seen)
        ordered_roots.extend(sub_roots)
    ordered_roots.append(root)
    return ordered_roots, direct_includes


def _collect_defaults(root: ET.Element, defaults: dict[str, dict[str, dict[str, str]]]) -> None:
    def _walk_def(el: ET.Element, inherited: dict[str, dict[str, str]]):
        merged = {tag: dict(attrs) for tag, attrs in inherited.items()}
        for ch in el:
            if ch.tag != "default":
                merged.setdefault(ch.tag, {}).update(ch.attrib)
        cls = el.attrib.get("class")
        if cls:
            if cls in defaults:
                raise AssertionError(f"Duplicate MJCF <default class='{cls}'>")
            defaults[cls] = merged
        for sub in el.findall("default"):
            _walk_def(sub, merged)

    for top in root.findall("default"):
        _walk_def(top, {})


def _parse_mjcf(path: Path) -> dict:
    """Parse MJCF file (resolving `<include>` recursively) and enforce full referential integrity."""
    roots, direct_includes = _load_mjcf_roots(path)

    compiler_attrs: dict[str, str] = {}
    option_attrs: dict[str, str] = {}
    defaults: dict[str, dict[str, dict[str, str]]] = {}
    materials: set[str] = set()
    textures: list[dict[str, str]] = []
    has_visual = False
    has_statistic = False

    for rt in roots:
        for el in rt.findall("compiler"):
            compiler_attrs.update(el.attrib)
        for el in rt.findall("option"):
            option_attrs.update(el.attrib)
        _collect_defaults(rt, defaults)
        if rt.find("visual") is not None:
            has_visual = True
        if rt.find("statistic") is not None:
            has_statistic = True
        for asset in rt.findall("asset"):
            for mat in asset.findall("material"):
                mname = mat.attrib["name"]
                if mname in materials:
                    raise AssertionError(f"{path.name}: duplicate material {mname}")
                materials.add(mname)
            for tex in asset.findall("texture"):
                textures.append(dict(tex.attrib))

    bodies: dict[str, dict] = {}
    joints: dict[str, dict] = {}
    sites: dict[str, dict] = {}
    geoms: dict[str, dict] = {}
    lights: list[dict[str, str]] = []
    qpos_order: list[tuple[str, int, str]] = []  # (name, dim, kind)

    def _record_geom(gm: ET.Element, owner_body: str, in_robot: bool) -> None:
        gname = gm.attrib.get("name")
        cls = gm.attrib.get("class")
        if cls is not None and cls not in defaults:
            raise AssertionError(f"{path.name}: geom {gname or '<unnamed>'} references unknown class '{cls}'")
        mat = gm.attrib.get("material")
        if mat is not None and mat not in materials:
            raise AssertionError(f"{path.name}: geom {gname or '<unnamed>'} references unknown material '{mat}'")
        eff_attrs = dict(defaults[cls].get("geom", {})) if cls else {}
        eff_attrs.update(gm.attrib)
        key = gname if gname is not None else f"<unnamed@{owner_body}#{len(geoms)}>"
        if gname is not None and gname in geoms:
            raise AssertionError(f"{path.name}: duplicate MJCF geom {gname}")
        geoms[key] = {
            "name": gname,
            "body": owner_body,
            "in_robot": in_robot,
            "class": cls,
            "type": eff_attrs.get("type", "sphere"),
            "size": _vec(eff_attrs["size"]) if "size" in eff_attrs else None,
            "pos": _vec(eff_attrs.get("pos", "0 0 0")),
            "contype": eff_attrs.get("contype", "1"),
            "conaffinity": eff_attrs.get("conaffinity", "1"),
            "group": eff_attrs.get("group", "0"),
            "condim": eff_attrs.get("condim", "3"),
            "friction": eff_attrs.get("friction"),
            "solref": eff_attrs.get("solref"),
            "priority": eff_attrs.get("priority"),
            "margin": eff_attrs.get("margin"),
            "material": mat,
        }

    def _walk_body(el: ET.Element, parent: str | None, in_robot: bool) -> None:
        bname = el.attrib["name"]
        if bname in bodies:
            raise AssertionError(f"{path.name}: duplicate MJCF body {bname}")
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
            "freejoints": [],
            "children": [],
        }
        for lg in el.findall("light"):
            lights.append(dict(lg.attrib))
        for fj in el.findall("freejoint"):
            fj_name = fj.attrib.get("name", f"{bname}_free")
            info["freejoints"].append(fj_name)
            qpos_order.append((fj_name, 7, "free"))
        for jn in el.findall("joint"):
            jname = jn.attrib["name"]
            if jname in joints:
                raise AssertionError(f"{path.name}: duplicate MJCF joint {jname}")
            cls = jn.attrib.get("class")
            if cls is not None and cls not in defaults:
                raise AssertionError(f"{path.name}: joint {jname} references unknown class '{cls}'")
            j_eff = dict(defaults[cls].get("joint", {})) if cls else {}
            j_eff.update(jn.attrib)
            jtype = j_eff.get("type", "hinge")
            axis = _vec(j_eff.get("axis", "0 0 1"))
            rng = _vec(j_eff["range"]) if "range" in j_eff else None
            joints[jname] = {"body": bname, "type": jtype, "axis": axis, "range": rng, "in_robot": in_robot}
            info["joints"].append(jname)
            qpos_order.append((jname, 1, jtype))
        for st in el.findall("site"):
            sname = st.attrib["name"]
            if sname in sites:
                raise AssertionError(f"{path.name}: duplicate MJCF site {sname}")
            sites[sname] = {
                "body": bname,
                "pos": _vec(st.attrib.get("pos", "0 0 0")),
                "quat": _vec(st.attrib.get("quat", "1 0 0 0")),
            }
        for gm in el.findall("geom"):
            _record_geom(gm, bname, in_robot)
        bodies[bname] = info
        if parent is not None:
            bodies[parent]["children"].append(bname)
        for ch in el.findall("body"):
            _walk_body(ch, bname, in_robot)

    wb_found = False
    for rt in roots:
        for wb in rt.findall("worldbody"):
            wb_found = True
            for lg in wb.findall("light"):
                lights.append(dict(lg.attrib))
            for gm in wb.findall("geom"):
                _record_geom(gm, "world", False)
            for b in wb.findall("body"):
                _walk_body(b, None, b.attrib["name"] == "base_link")
    if not wb_found:
        raise AssertionError(f"{path.name}: missing <worldbody>")

    actuators: dict[str, dict] = {}
    actuator_order: list[str] = []
    for rt in roots:
        for act_el in rt.findall("actuator"):
            for a in act_el:
                aname = a.attrib["name"]
                if aname in actuators:
                    raise AssertionError(f"{path.name}: duplicate MJCF actuator {aname}")
                jname = a.attrib["joint"]
                if jname not in joints:
                    raise AssertionError(f"{path.name}: actuator {aname} references missing joint {jname}")
                actuators[aname] = {
                    "tag": a.tag,
                    "joint": jname,
                    "ctrlrange": _vec(a.attrib["ctrlrange"]) if "ctrlrange" in a.attrib else None,
                    "forcerange": _vec(a.attrib["forcerange"]) if "forcerange" in a.attrib else None,
                }
                actuator_order.append(aname)

    for rt in roots:
        for eq_el in rt.findall("equality"):
            for e in eq_el.findall("joint"):
                for attr in ("joint1", "joint2"):
                    if e.attrib[attr] not in joints:
                        raise AssertionError(f"{path.name}: equality references missing joint {e.attrib[attr]}")

    contact_excludes: set[tuple[str, str]] = set()
    contact_pairs: list[dict[str, str]] = []
    for rt in roots:
        for cnt_el in rt.findall("contact"):
            for ex in cnt_el.findall("exclude"):
                b1, b2 = ex.attrib["body1"], ex.attrib["body2"]
                if b1 not in bodies or b2 not in bodies:
                    raise AssertionError(f"{path.name}: exclude references missing body ({b1}, {b2})")
                contact_excludes.add(tuple(sorted((b1, b2))))
            for pr in cnt_el.findall("pair"):
                g1, g2 = pr.attrib["geom1"], pr.attrib["geom2"]
                if g1 not in geoms or g2 not in geoms:
                    raise AssertionError(f"{path.name}: contact pair references missing geom ({g1}, {g2})")
                for gname in (g1, g2):
                    ginfo = geoms[gname]
                    if ginfo["class"] == "visual" or (ginfo["contype"] == "0" and ginfo["conaffinity"] == "0"):
                        raise AssertionError(f"{path.name}: contact pair ({g1}, {g2}) references visual-only geom {gname}")
                if "friction" in pr.attrib:
                    fr = _vec(pr.attrib["friction"])
                    if len(fr) != 5 or any(v <= 0.0 for v in fr):
                        raise AssertionError(f"{path.name}: contact pair ({g1}, {g2}) invalid 5-tuple friction {fr}")
                contact_pairs.append(dict(pr.attrib))

    sensors: list[tuple[str, str]] = []
    for rt in roots:
        for sens_el in rt.findall("sensor"):
            for s in sens_el:
                sensors.append((s.tag, s.attrib["name"]))
                if "site" in s.attrib and s.attrib["site"] not in sites:
                    raise AssertionError(f"{path.name}: sensor {s.attrib['name']} missing site {s.attrib['site']}")
                if "objname" in s.attrib and s.attrib.get("objtype") == "site" and s.attrib["objname"] not in sites:
                    raise AssertionError(f"{path.name}: sensor {s.attrib['name']} missing site {s.attrib['objname']}")
                if "joint" in s.attrib and s.attrib["joint"] not in joints:
                    raise AssertionError(f"{path.name}: sensor {s.attrib['name']} missing joint {s.attrib['joint']}")
                if "actuator" in s.attrib and s.attrib["actuator"] not in actuators:
                    raise AssertionError(f"{path.name}: sensor {s.attrib['name']} missing actuator {s.attrib['actuator']}")

    nq = sum(dim for _, dim, _ in qpos_order)
    nu = len(actuators)
    keyframes: list[str] = []
    seen_kf: set[str] = set()
    for rt in roots:
        for kf_el in rt.findall("keyframe"):
            for k in kf_el.findall("key"):
                kname = k.attrib["name"]
                if kname in seen_kf:
                    raise AssertionError(f"{path.name}: duplicate keyframe {kname}")
                seen_kf.add(kname)
                qp = _vec(k.attrib["qpos"])
                ct = _vec(k.attrib["ctrl"])
                if len(qp) != nq:
                    raise AssertionError(f"{path.name}: keyframe {kname} qpos len {len(qp)} != nq {nq}")
                if len(ct) != nu:
                    raise AssertionError(f"{path.name}: keyframe {kname} ctrl len {len(ct)} != nu {nu}")
                # Check freejoint unit quaternions and joint range bounds
                idx = 0
                for qname, dim, kind in qpos_order:
                    if kind == "free":
                        qw, qx, qy, qz = qp[idx + 3 : idx + 7]
                        qn = math.sqrt(qw * qw + qx * qx + qy * qy + qz * qz)
                        if abs(qn - 1.0) > 1e-5:
                            raise AssertionError(f"{path.name}: keyframe {kname} freejoint {qname} quat norm {qn}")
                    else:
                        rng = joints[qname]["range"]
                        if rng is not None:
                            val = qp[idx]
                            if val < rng[0] - 1e-5 or val > rng[1] + 1e-5:
                                raise AssertionError(f"{path.name}: keyframe {kname} joint {qname}={val} outside {rng}")
                    idx += dim
                for aname, cval in zip(actuator_order, ct):
                    cr = actuators[aname]["ctrlrange"]
                    if cr is not None and (cval < cr[0] - 1e-5 or cval > cr[1] + 1e-5):
                        raise AssertionError(f"{path.name}: keyframe {kname} ctrl {aname}={cval} outside {cr}")
                keyframes.append(kname)

    return {
        "path": path,
        "includes": direct_includes,
        "compiler": compiler_attrs,
        "option": option_attrs,
        "defaults": defaults,
        "materials": materials,
        "textures": textures,
        "has_visual": has_visual,
        "has_statistic": has_statistic,
        "lights": lights,
        "bodies": bodies,
        "joints": joints,
        "sites": sites,
        "geoms": geoms,
        "actuators": actuators,
        "contact_excludes": contact_excludes,
        "contact_pairs": contact_pairs,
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


# ------------------------------------------------------------------ Menagerie Compliance Gate
def _verify_menagerie_compliance(robot: dict, studio: dict, tabletop: dict, scene_spec: dict) -> None:
    """Enforce MuJoCo Menagerie model/scene separation, contact defaults, clearances, and packaging."""
    # 1. Pure robot XML (test_no_lights_in_base_xml + zero floor/table/props/keyframes)
    assert robot["includes"] == [], f"rwc_h1a.xml must not include external scenes, got {robot['includes']}"
    assert len(robot["lights"]) == 0, f"test_no_lights_in_base_xml FAILED: {len(robot['lights'])} lights in rwc_h1a.xml"
    assert len(robot["keyframes"]) == 0, "rwc_h1a.xml must omit <keyframe> (scene*.xml owns keyframes for freejoint safety)"
    assert "floor" not in robot["geoms"], "rwc_h1a.xml must not contain floor geom"
    scene_leaks = [b for b in robot["bodies"] if not robot["bodies"][b]["in_robot"] or b.startswith("scene_")]
    assert not scene_leaks, f"rwc_h1a.xml leaked non-robot bodies: {scene_leaks}"
    assert len(robot["bodies"]) == 24, f"Expected 24 pure robot bodies, got {len(robot['bodies'])}"
    assert robot["nq"] == 27 and robot["nu"] == 18 and len(robot["sensors"]) == 79
    for forbidden_mat in ("groundplane", "mat_table", "mat_bin", "mat_red", "mat_teal", "mat_amber"):
        assert forbidden_mat not in robot["materials"], f"rwc_h1a.xml leaked scene material {forbidden_mat}"

    # 2. Compiler, solver, and default class hierarchy
    assert robot["compiler"].get("angle") == "radian"
    assert robot["compiler"].get("coordinate") == "local"
    assert robot["compiler"].get("inertiafromgeom") == "false"
    assert robot["compiler"].get("autolimits") == "true"
    assert robot["option"].get("integrator") == "implicitfast"
    assert robot["option"].get("cone") == "elliptic"
    assert robot["option"].get("impratio") == "10"

    defs = robot["defaults"]
    for cls_name in ("visual", "collision", "collision_gripper", "arm_joint", "wheel_joint", "grip_joint"):
        assert cls_name in defs, f"Missing <default class='{cls_name}'> in rwc_h1a.xml"
    vis_g = defs["visual"].get("geom", {})
    assert vis_g.get("contype") == "0" and vis_g.get("conaffinity") == "0" and vis_g.get("group") == "2"
    col_g = defs["collision"].get("geom", {})
    assert col_g.get("group") == "3" and col_g.get("condim") == "3"
    assert col_g.get("margin") in (None, "0", "0.0")
    grip_g = defs["collision_gripper"].get("geom", {})
    assert grip_g.get("group") == "3" and grip_g.get("condim") == "6"
    assert grip_g.get("priority") == "1" and grip_g.get("solref") == "0.01 1"
    assert grip_g.get("friction") == "1.0 0.005 0.0001"
    assert grip_g.get("margin") in (None, "0", "0.0")

    # Every robot geom must explicitly declare visual / collision / collision_gripper
    finger_col_names = {f"{s}_hand_p1_finger_{f}_col" for s in ("r", "l") for f in ("a", "b")}
    for gname, ginfo in robot["geoms"].items():
        cls = ginfo["class"]
        assert cls in ("visual", "collision", "collision_gripper"), f"Robot geom {gname} missing Menagerie class ({cls})"
        if gname.endswith("_vis"):
            assert cls == "visual" and ginfo["contype"] == "0" and ginfo["conaffinity"] == "0" and ginfo["group"] == "2"
        elif gname.endswith("_col"):
            assert ginfo["group"] == "3"
            if gname in finger_col_names:
                assert cls == "collision_gripper" and ginfo["condim"] == "6" and ginfo["priority"] == "1"
            else:
                assert cls == "collision"
        else:
            raise AssertionError(f"Robot geom {gname} should end with _vis or _col")
    assert finger_col_names.issubset(robot["geoms"].keys())

    # Zero-offset wrist-roll seam exclusions must exist on both arms
    for side in ("r", "l"):
        pair = tuple(sorted((f"{side}_wrist_pitch_link", f"{side}_hand_p1_base_link")))
        assert pair in robot["contact_excludes"], f"Missing zero-offset wrist-roll exclusion {pair}"

    # 3. Studio scene.xml
    assert studio["includes"] == ["rwc_h1a.xml"]
    assert len(studio["lights"]) >= 1 and "floor" in studio["geoms"]
    assert studio["has_visual"] and studio["has_statistic"]
    assert studio["nq"] == 27 and studio["nu"] == 18 and len(studio["sensors"]) == 79
    assert len(studio["bodies"]) == 24
    for req_kf in ("home", "ready_manipulate", "safe_retract", "zero", "reach", "table"):
        assert req_kf in studio["keyframes"], f"scene.xml missing keyframe {req_kf}"
    studio_wheel_pairs = {
        tuple(sorted((p["geom1"], p["geom2"]))) for p in studio["contact_pairs"]
    }
    for w in ("wheel_fr_col", "wheel_fl_col", "wheel_rl_col", "wheel_rr_col"):
        assert tuple(sorted(("floor", w))) in studio_wheel_pairs

    # 4. Tabletop scene_tabletop.xml
    assert tabletop["includes"] == ["rwc_h1a.xml"]
    assert len(tabletop["lights"]) >= 1 and "floor" in tabletop["geoms"]
    assert tabletop["has_visual"] and tabletop["has_statistic"]
    assert tabletop["nq"] == 48 and tabletop["nu"] == 18 and len(tabletop["sensors"]) == 79
    assert len(tabletop["bodies"]) == 29
    for req_body in ("scene_table", "scene_bin_a", "scene_red_cube", "scene_teal_cube", "scene_amber_cube"):
        assert req_body in tabletop["bodies"], f"scene_tabletop.xml missing body {req_body}"
    for req_kf in ("home", "ready_manipulate", "safe_retract", "zero", "reach", "table"):
        assert req_kf in tabletop["keyframes"], f"scene_tabletop.xml missing keyframe {req_kf}"
    for gname, ginfo in tabletop["geoms"].items():
        if gname != "floor":
            assert ginfo["class"] in ("visual", "collision", "collision_gripper"), f"Tabletop geom {gname} missing class"

    # Verify 4 wheel-floor pairs + 12 isotropic condim=6 fingertip-cube pairs
    tt_pairs = {(p["geom1"], p["geom2"]): p for p in tabletop["contact_pairs"]}
    assert len(tt_pairs) == 16, f"Expected 16 contact pairs in scene_tabletop.xml, got {len(tt_pairs)}"
    cube_cols = ("scene_red_cube_col", "scene_teal_cube_col", "scene_amber_cube_col")
    for c_col in cube_cols:
        for f_col in sorted(finger_col_names):
            pr = tt_pairs.get((f_col, c_col)) or tt_pairs.get((c_col, f_col))
            assert pr is not None, f"Missing fingertip-cube contact pair ({f_col}, {c_col})"
            assert pr.get("condim") == "6" and pr.get("solref") == "0.01 1"
            fr = _vec(pr["friction"])
            assert abs(fr[0] - fr[1]) < 1e-9 and fr[0] >= 0.8, f"Fingertip pair ({f_col}, {c_col}) must have isotropic friction >= 0.8, got {fr}"

    # Verify tabletop cube parity with scene.rs, flush resting on table, & zero bin overlap
    table_top = tabletop["geoms"]["scene_table_top_col"]
    table_z_top = table_top["pos"][2] + table_top["size"][2]
    assert abs(table_z_top - scene_spec["table"]["z_mm"] * 1e-3) < 1e-6
    bin_floor = tabletop["geoms"]["scene_bin_floor_col"]
    bin_xmin = bin_floor["pos"][0] - bin_floor["size"][0]
    bin_xmax = bin_floor["pos"][0] + bin_floor["size"][0]
    bin_ymin = bin_floor["pos"][1] - bin_floor["size"][1]
    bin_ymax = bin_floor["pos"][1] + bin_floor["size"][1]
    spec_blocks = {f"scene_{blk['id']}": blk for blk in scene_spec["blocks"]}
    cube_boxes = []
    for cname in ("scene_red_cube", "scene_teal_cube", "scene_amber_cube"):
        bpos = tabletop["bodies"][cname]["pos"]
        hsz = tabletop["geoms"][f"{cname}_col"]["size"]
        exp_pos = tuple(v * 1e-3 for v in spec_blocks[cname]["pos_mm"])
        assert max(abs(a - b) for a, b in zip(bpos, exp_pos)) < 1e-6, f"{cname} pos {bpos} != scene.rs {exp_pos}"
        assert abs((bpos[2] - hsz[2]) - table_z_top) < 1e-6, f"{cname} not flush on table top"
        # Ensure cube lies outside bin walls (no initial wall interpenetration)
        ov_x = (bpos[0] + hsz[0] > bin_xmin) and (bpos[0] - hsz[0] < bin_xmax)
        ov_y = (bpos[1] + hsz[1] > bin_ymin) and (bpos[1] - hsz[1] < bin_ymax)
        assert not (ov_x and ov_y), f"{cname} overlaps scene_bin_a at initial pose"
        cube_boxes.append((cname, bpos, hsz))
    for i in range(len(cube_boxes)):
        for j in range(i + 1, len(cube_boxes)):
            n1, p1, h1 = cube_boxes[i]
            n2, p2, h2 = cube_boxes[j]
            dist_xy = math.hypot(p1[0] - p2[0], p1[1] - p2[1])
            assert dist_xy >= (h1[0] + h2[0]), f"Cube center distance {dist_xy:.4f} m < cube size between {n1} and {n2}"

    # 5. Menagerie directory packaging files
    lic_path = DESC_DIR / "LICENSE"
    hw_lic_path = REPO_ROOT / "hardware" / "LICENSE"
    assert lic_path.is_file() and lic_path.read_bytes() == hw_lic_path.read_bytes(), "description/LICENSE must match verbatim hardware/LICENSE (CERN-OHL-W-2.0)"
    ch_path = DESC_DIR / "CHANGELOG.md"
    assert ch_path.is_file()
    ch_txt = ch_path.read_text(encoding="utf-8")
    assert "0.2.0" in ch_txt and "0.1.0" in ch_txt
    rm_path = DESC_DIR / "README.md"
    assert rm_path.is_file()
    rm_txt = rm_path.read_text(encoding="utf-8")
    for req_ref in ("rwc_h1a.xml", "scene.xml", "scene_tabletop.xml"):
        assert req_ref in rm_txt, f"description/README.md missing reference to {req_ref}"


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


# ------------------------------------------------------------------ Live MuJoCo Halton Smoke
def _run_mujoco_smoke(models: list[tuple[str, Path, dict]]) -> str:
    """Run Menagerie-style 0.1 s Halton pseudorandom control-noise zero-warning check on each MJCF."""
    import mujoco  # type: ignore

    summaries = []
    for label, xml_path, parsed in models:
        model = mujoco.MjModel.from_xml_path(str(xml_path))
        data = mujoco.MjData(model)
        assert model.nq == parsed["nq"], f"{label}: model.nq {model.nq} != {parsed['nq']}"
        assert model.nu == parsed["nu"], f"{label}: model.nu {model.nu} != {parsed['nu']}"
        assert model.nsensor == len(parsed["sensors"]), f"{label}: model.nsensor {model.nsensor} != {len(parsed['sensors'])}"
        assert model.nkey == len(parsed["keyframes"]), f"{label}: model.nkey {model.nkey} != {len(parsed['keyframes'])}"

        if model.nkey > 0:
            mujoco.mj_resetDataKeyframe(model, data, 0)
        else:
            mujoco.mj_resetData(model, data)

        nsteps = max(1, int(round(0.1 / float(model.opt.timestep))))
        for step_idx in range(nsteps):
            for act_idx in range(model.nu):
                lo, hi = float(model.actuator_ctrlrange[act_idx, 0]), float(model.actuator_ctrlrange[act_idx, 1])
                u = float(mujoco.mju_Halton(step_idx + 1, _PRIMES[act_idx]))
                data.ctrl[act_idx] = lo + u * (hi - lo)
            mujoco.mj_step(model, data)

        warnings_nonzero = [int(w) for w in data.warning.number if int(w) != 0]
        assert not warnings_nonzero, f"{label}: MuJoCo runtime warnings non-zero: {list(data.warning.number)}"
        assert all(math.isfinite(float(x)) for x in data.qpos), f"{label}: non-finite qpos"
        assert all(math.isfinite(float(x)) for x in data.qvel), f"{label}: non-finite qvel"
        assert all(math.isfinite(float(x)) for x in data.sensordata), f"{label}: non-finite sensordata"
        summaries.append(f"{label}(nq={model.nq},nu={model.nu},nkey={model.nkey},{nsteps}st/0warn)")
    return "PASS [" + ", ".join(summaries) + "]"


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


def verify(require_mujoco_smoke: bool = False) -> int:
    urdf_path = DESC_DIR / "rwc_h1a.urdf"
    mjcf_path = DESC_DIR / "rwc_h1a.xml"
    scene_path = DESC_DIR / "scene.xml"
    tabletop_path = DESC_DIR / "scene_tabletop.xml"

    urdf = _parse_urdf(urdf_path)
    mjcf = _parse_mjcf(mjcf_path)
    studio = _parse_mjcf(scene_path)
    tabletop = _parse_mjcf(tabletop_path)

    # 0. Menagerie compliance gate (pure robot XML, scenes, contact classes, packaging)
    scene_spec = gen._parse_scene_rs(REPO_ROOT / "software/rust-pilot/crates/rwc-core/src/scene.rs")
    _verify_menagerie_compliance(mjcf, studio, tabletop, scene_spec)

    calc = json.loads((REPO_ROOT / "hardware/humanoid-a/calc/calc-results.json").read_text(encoding="utf-8"))
    rust_kin = _parse_rust_kin(REPO_ROOT / "software/rust-pilot/crates/rwc-core/src/kin.rs")
    hcore = _parse_hcore_cpp(
        SW_ROOT / "firmware/h-core/src/core.cpp",
        SW_ROOT / "firmware/h-core/src/manifest_tables.hpp",
    )
    sense = gen._parse_sense_a(REPO_ROOT / "hardware/humanoid-a/calc/sense_a.py")

    # 1. Mass & Inertia checks (URDF & all 3 MJCF files)
    expected_mass_kg = calc["poses"]["rest"]["mass_g"] / 1000.0
    urdf_mass = 0.0
    for lname, info in urdf["links"].items():
        if info["diag"] is not None:
            _check_inertia(f"URDF:{lname}", info["mass"], info["diag"])
            urdf_mass += info["mass"]
    assert abs(urdf_mass - expected_mass_kg) < 1e-6, f"URDF mass {urdf_mass} != {expected_mass_kg}"

    mjcf_robot_mass = 0.0
    for label, parsed in (("rwc_h1a.xml", mjcf), ("scene.xml", studio), ("scene_tabletop.xml", tabletop)):
        rmass = 0.0
        for bname, info in parsed["bodies"].items():
            if info["diag"] is not None:
                _check_inertia(f"{label}:{bname}", info["mass"], info["diag"])
                if info["in_robot"]:
                    rmass += info["mass"]
        assert abs(rmass - expected_mass_kg) < 1e-6, f"{label} robot mass {rmass} != {expected_mass_kg}"
        if label == "rwc_h1a.xml":
            mjcf_robot_mass = rmass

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
                z_axis = (urdf_zero[ln][0][2], urdf_zero[ln][1][2], urdf_zero[ln][2][2])
                t_hit = -up[2] / z_axis[2]
                hx, hy = up[0] + t_hit * z_axis[0], up[1] + t_hit * z_axis[1]
                exp_u = (sense["sensor_u_mm"] + sense["sensor_z_mm"] * math.tan(sense["sensor_tilt_deg"] * DEG)) * 1e-3
                exp_r = math.hypot(exp_u, sense["sensor_v_mm"] * 1e-3)
                assert abs(math.hypot(hx, hy) - exp_r) < 5e-4

    # 4. 500 Random Forward-Kinematics Parity Checks (URDF & MJCF vs kin.py across BOTH arms)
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

    # 5. Bit-for-bit determinism check across all 4 generated files
    with tempfile.TemporaryDirectory(prefix="rwc-desc-det-") as td:
        out1 = gen.generate(Path(td))
        out2 = gen.generate(Path(td))
        for key, disk_path in (
            ("urdf", urdf_path),
            ("mjcf", mjcf_path),
            ("scene", scene_path),
            ("scene_tabletop", tabletop_path),
        ):
            h_disk = hashlib.sha256(disk_path.read_bytes()).hexdigest()
            h1 = hashlib.sha256(out1[key][1].encode("utf-8")).hexdigest()
            h2 = hashlib.sha256(out2[key][1].encode("utf-8")).hexdigest()
            assert h_disk == h1 == h2, f"Determinism / drift failure on {disk_path.name}"

    # 6. Optional (or --mujoco-smoke required) real MuJoCo Halton 0.1 s stability smoke
    has_mujoco = importlib.util.find_spec("mujoco") is not None
    if has_mujoco:
        mujoco_status = _run_mujoco_smoke([
            ("rwc_h1a.xml", mjcf_path, mjcf),
            ("scene.xml", scene_path, studio),
            ("scene_tabletop.xml", tabletop_path, tabletop),
        ])
    elif require_mujoco_smoke:
        print(
            "ERROR: --mujoco-smoke requested, but `mujoco` Python package is not installed in this environment.",
            file=sys.stderr,
        )
        return 1
    else:
        mujoco_status = "SKIP (mujoco package not installed in host Python)"

    moving_joints = sum(1 for j in urdf["joints"].values() if j["type"] != "fixed")
    print("verify_description summary:")
    print(f"  URDF: links={len(urdf['links'])} joints={len(urdf['joints'])} (moving={moving_joints}) mass={urdf_mass:.3f} kg")
    print(
        f"  MJCF robot (rwc_h1a.xml): bodies={len(mjcf['bodies'])} robot_mass={mjcf_robot_mass:.3f} kg "
        f"actuators={mjcf['nu']} sensors={len(mjcf['sensors'])} lights=0 keyframes=0 nq={mjcf['nq']}"
    )
    print(
        f"  MJCF scenes: scene.xml(nq={studio['nq']},keyframes={len(studio['keyframes'])},pairs={len(studio['contact_pairs'])}) "
        f"scene_tabletop.xml(nq={tabletop['nq']},keyframes={len(tabletop['keyframes'])},pairs={len(tabletop['contact_pairs'])})"
    )
    print("  Menagerie static gate: PASS (no_lights_in_base_xml, visual/collision/collision_gripper condim=6, elliptic/impratio=10, autolimits=true, LICENSE+CHANGELOG)")
    print(f"  COM @ rest: ({rest_com_mm[0]:.2f}, {rest_com_mm[1]:.2f}, {rest_com_mm[2]:.2f}) mm vs calc {exp_cog_mm} mm (err={com_err_mm:.3f} mm)")
    print(f"  4-way parity (kin.py / kin.rs / h-core / sense_a.py): 500 random R/L FK max_pos_err={max_pos_err_mm:.6f} mm max_ori_err={max_ori_err_deg:.6f} deg")
    print(f"  ToF frames: collar={collar_count} edge={edge_count} (total=20, verified vs sense_a.py)")
    print(f"  Determinism: bit-identical SHA-256 on 4/4 files; MuJoCo Halton 0.1s smoke: {mujoco_status}")
    print("  result: PASS (0 errors)")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Verify RWC-H1A URDF, MuJoCo Menagerie MJCF, and 4-way geometry parity.")
    ap.add_argument(
        "--mujoco-smoke",
        action="store_true",
        help="Require real `mujoco` Python package and run 0.1 s Halton zero-warning stability smoke on all 3 MJCF files.",
    )
    args = ap.parse_args(argv)
    return verify(require_mujoco_smoke=args.mujoco_smoke)


if __name__ == "__main__":
    sys.exit(main())
