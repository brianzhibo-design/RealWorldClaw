#!/usr/bin/env python3
"""Verify RWC-H1A-04-505 (K2) Arm Mechanical Zeroing & Calibration Jig.

Pure Python standard-library verifier (CI-ready without manifold3d/trimesh installed).
When --regen is passed (or when manifold3d/trimesh are available and requested),
also checks bit-for-bit deterministic STL regeneration via cad/arm_zero_jig.py --check.

Checks performed:
  1. Binary STL structural integrity: 80-byte header, exact 84 + 50*N byte size,
     positive signed volume (divergence theorem), exact closed manifold edge parity
     (every edge shared by 2 opposite half-edges -> watertight), min_z == 0.0 mm,
     bounding box <= 220 x 220 x 220 mm matching expected CAD dimensions.
  2. Residual angular error math (< 0.50 deg on upper arm, forearm, RSS, and 90-deg shelf).
  3. Cross-source link-length parity (L_UPPER=95, L_FORE=90, L_WRIST=96 mm, total=281 mm)
     against software/humanoid-a/rwc_h1a/kin.py and hardware/humanoid-a/description/rwc_h1a.urdf.
  4. All relative Markdown links in README.md resolve to existing repository files.
"""

from __future__ import annotations

import argparse
import hashlib
import math
import re
import struct
import subprocess
import sys
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path
from typing import Any

sys.dont_write_bytecode = True

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent.parent.parent
STL_PATH = HERE / "stl" / "04-505_arm_zero_jig.stl"
CAD_SCRIPT = HERE / "cad" / "arm_zero_jig.py"
README_PATH = HERE / "README.md"
KIN_PY = REPO_ROOT / "software" / "humanoid-a" / "rwc_h1a" / "kin.py"
URDF_PATH = REPO_ROOT / "hardware" / "humanoid-a" / "description" / "rwc_h1a.urdf"

EXPECTED_DIMS = (176.00, 124.65, 26.00)
EXPECTED_VOL_CM3 = 37.59
BED_LIMIT_MM = 220.0


def inspect_binary_stl_stdlib(path: Path) -> dict[str, object]:
    """Parse binary STL in pure stdlib and verify watertightness + signed volume."""
    data = path.read_bytes()
    if len(data) < 84:
        raise ValueError(f"STL too small: {len(data)} bytes")
    tri_count = struct.unpack_from("<I", data, 80)[0]
    expected_bytes = 84 + 50 * tri_count
    if len(data) != expected_bytes:
        raise ValueError(f"STL size {len(data)} != 84 + 50*{tri_count} ({expected_bytes})")
    if tri_count == 0:
        raise ValueError("STL has 0 triangles")

    min_x = min_y = min_z = math.inf
    max_x = max_y = max_z = -math.inf
    vol6 = 0.0

    # Track directed half-edges on exact float32 vertex coordinates
    edge_counts: dict[tuple[tuple[float, float, float], tuple[float, float, float]], int] = defaultdict(int)
    directed_edges: dict[tuple[tuple[float, float, float], tuple[float, float, float]], int] = defaultdict(int)
    dup_vert_tris = 0

    offset = 84
    for _ in range(tri_count):
        vals = struct.unpack_from("<12fH", data, offset)
        offset += 50
        v0 = (vals[3], vals[4], vals[5])
        v1 = (vals[6], vals[7], vals[8])
        v2 = (vals[9], vals[10], vals[11])

        if v0 == v1 or v1 == v2 or v2 == v0:
            dup_vert_tris += 1
            continue

        for x, y, z in (v0, v1, v2):
            if x < min_x:
                min_x = x
            if x > max_x:
                max_x = x
            if y < min_y:
                min_y = y
            if y > max_y:
                max_y = y
            if z < min_z:
                min_z = z
            if z > max_z:
                max_z = z

        # Signed tetrahedron volume * 6 = v0 . (v1 x v2)
        cx = v1[1] * v2[2] - v1[2] * v2[1]
        cy = v1[2] * v2[0] - v1[0] * v2[2]
        cz = v1[0] * v2[1] - v1[1] * v2[0]
        vol6 += v0[0] * cx + v0[1] * cy + v0[2] * cz

        for a, b in ((v0, v1), (v1, v2), (v2, v0)):
            directed_edges[(a, b)] += 1
            und = (a, b) if a < b else (b, a)
            edge_counts[und] += 1

    non_manifold_edges = sum(1 for c in edge_counts.values() if c != 2)
    orientation_mismatches = sum(
        1 for (a, b), c in directed_edges.items() if c != 1 or directed_edges.get((b, a), 0) != 1
    )

    return {
        "bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "triangles": tri_count,
        "dup_vert_tris": dup_vert_tris,
        "bounds_min": (min_x, min_y, min_z),
        "bounds_max": (max_x, max_y, max_z),
        "dims": (max_x - min_x, max_y - min_y, max_z - min_z),
        "volume_cm3": (vol6 / 6.0) / 1000.0,
        "watertight": dup_vert_tris == 0 and non_manifold_edges == 0 and orientation_mismatches == 0,
        "non_manifold_edges": non_manifold_edges,
        "orientation_mismatches": orientation_mismatches,
    }


def check_kin_urdf_parity(cad_mod: Any, errs: list[str]) -> None:
    if not KIN_PY.exists():
        errs.append(f"Missing kin.py: {KIN_PY}")
    else:
        kin_txt = KIN_PY.read_text(encoding="utf-8")
        for name, expected in (
            ("L_UPPER", cad_mod.L_UPPER),
            ("L_FORE", cad_mod.L_FORE),
            ("L_WRIST", cad_mod.L_WRIST),
        ):
            m = re.search(rf"^{name}\s*=\s*([0-9.]+)", kin_txt, re.M)
            if not m:
                errs.append(f"kin.py missing {name}")
            elif abs(float(m.group(1)) - expected) > 1e-3:
                errs.append(f"kin.py {name}={m.group(1)} != jig {expected}")

    if not URDF_PATH.exists():
        errs.append(f"Missing URDF: {URDF_PATH}")
    else:
        root = ET.fromstring(URDF_PATH.read_text(encoding="utf-8"))
        urdf_z: dict[str, float] = {}
        for j in root.findall("joint"):
            jname = j.attrib.get("name", "")
            org = j.find("origin")
            if org is not None and "xyz" in org.attrib:
                parts = [float(x) for x in org.attrib["xyz"].split()]
                urdf_z[jname] = abs(parts[2]) * 1000.0  # m -> mm
        for jname, expected in (
            ("j_r_s3", cad_mod.L_UPPER),
            ("j_l_s3", cad_mod.L_UPPER),
            ("j_r_s4", cad_mod.L_FORE),
            ("j_l_s4", cad_mod.L_FORE),
            ("j_r_s5", cad_mod.L_WRIST),
            ("j_l_s5", cad_mod.L_WRIST),
        ):
            if jname not in urdf_z:
                errs.append(f"URDF missing joint {jname}")
            elif abs(urdf_z[jname] - expected) > 1e-2:
                errs.append(f"URDF {jname} |z|={urdf_z[jname]:.2f} mm != jig {expected:.2f} mm")


def check_readme_links(errs: list[str]) -> int:
    if not README_PATH.exists():
        errs.append(f"Missing README: {README_PATH}")
        return 0
    txt = README_PATH.read_text(encoding="utf-8")
    links = re.findall(r"\[[^\]]+\]\(([^)]+)\)", txt)
    checked = 0
    for target in links:
        if target.startswith(("http://", "https://", "#", "mailto:")):
            continue
        clean = target.split("#", 1)[0]
        if not clean:
            continue
        checked += 1
        resolved = (README_PATH.parent / clean).resolve()
        if not resolved.exists():
            errs.append(f"Broken relative link in README.md: {target!r}")
    return checked


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--regen",
        action="store_true",
        help="Also run cad/arm_zero_jig.py --check to verify bit-for-bit STL regeneration",
    )
    parser.add_argument(
        "--python",
        default=sys.executable,
        help="Python interpreter with manifold3d+trimesh for --regen",
    )
    args = parser.parse_args(argv)

    errs: list[str] = []

    for req in (STL_PATH, CAD_SCRIPT, README_PATH):
        if not req.exists():
            errs.append(f"Missing required file: {req.relative_to(HERE)}")
    if errs:
        for e in errs:
            print(f"FAIL: {e}", file=sys.stderr)
        return 1

    # Import pure-stdlib constants & angular math from cad/arm_zero_jig.py
    sys.path.insert(0, str(CAD_SCRIPT.parent))
    import arm_zero_jig as cad_mod  # type: ignore[import-not-found]

    # 1. Binary STL stdlib verification
    info = inspect_binary_stl_stdlib(STL_PATH)
    dims = info["dims"]
    bmin = info["bounds_min"]
    vol = float(info["volume_cm3"])

    if not info["watertight"]:
        errs.append(
            f"STL not watertight: non_manifold={info['non_manifold_edges']}, "
            f"orient_err={info['orientation_mismatches']}"
        )
    if vol <= 0.0 or abs(vol - EXPECTED_VOL_CM3) > 0.25:
        errs.append(f"STL volume {vol:.2f} cm3 != expected {EXPECTED_VOL_CM3:.2f} cm3")
    if abs(bmin[2]) > 1e-3:
        errs.append(f"STL min_z={bmin[2]:.4f} mm != 0.0 mm")
    for ax, got, exp in zip(("X", "Y", "Z"), dims, EXPECTED_DIMS):
        if got > BED_LIMIT_MM:
            errs.append(f"STL {ax}={got:.2f} mm exceeds {BED_LIMIT_MM} mm bed")
        if abs(got - exp) > 0.1:
            errs.append(f"STL dim {ax}={got:.2f} mm != expected {exp:.2f} mm")

    # 2. Angular error tolerance (< 0.50 deg)
    m = cad_mod.compute_angular_metrics()
    for key in ("upper_deg_outer", "upper_deg_pin", "fore_deg_outer", "fore_deg_pin", "rss_outer_deg", "shelf90_deg"):
        if m[key] >= 0.50:
            errs.append(f"Angular error {key}={m[key]:.3f} deg >= 0.50 deg")

    # 3. Cross-source parity with kin.py and rwc_h1a.urdf
    check_kin_urdf_parity(cad_mod, errs)

    # 4. README relative links
    n_links = check_readme_links(errs)

    # 5. Optional deterministic regeneration check
    regen_status = "skipped (pass --regen)"
    if args.regen:
        proc = subprocess.run(
            [args.python, "-B", str(CAD_SCRIPT), "--check"],
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0:
            errs.append(f"Deterministic regen check failed: {proc.stderr.strip() or proc.stdout.strip()}")
            regen_status = "FAIL"
        else:
            regen_status = "PASS (bit-identical)"

    print(
        f"STL: {STL_PATH.name} | {info['bytes']} B | sha256={str(info['sha256'])[:12]} | "
        f"{info['triangles']} tris | bbox={dims[0]:.2f}x{dims[1]:.2f}x{dims[2]:.2f} mm | "
        f"V={vol:.2f} cm3 | watertight={info['watertight']}"
    )
    print(
        f"Angles (0.25 mm clr): upper={m['upper_deg_outer']:.3f} deg (pin {m['upper_deg_pin']:.3f}), "
        f"fore={m['fore_deg_outer']:.3f} deg (pin {m['fore_deg_pin']:.3f}), "
        f"RSS={m['rss_outer_deg']:.3f} deg (<0.50, TCP={m['tcp_err_outer_mm']:.2f} mm), "
        f"90deg={m['shelf90_deg']:.3f} deg"
    )
    print(f"Parity: kin.py + rwc_h1a.urdf (95/90/96 mm = 281 mm) | README links={n_links} | regen={regen_status}")

    if errs:
        for e in errs:
            print(f"FAIL: {e}", file=sys.stderr)
        return 1

    print("ALL CHECKS PASSED (04-505 calib-jig).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
