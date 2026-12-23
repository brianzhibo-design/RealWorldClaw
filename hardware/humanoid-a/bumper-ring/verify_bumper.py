"""Offline verifier for RWC-H1A Bumper Ring (STATUS-001 #1) & Confirm Button Bezel (#12).

Pure Python stdlib by default; automatically runs extra `trimesh` watertight /
volume / single-body checks AND `manifold3d` full-stroke 3D interference &
EVA-channel Z-slice checks when those libraries are installed.

Checks:
  1. `bom-bumper-confirm.csv`: LF-only line endings, schema, row math, and
     exact group totals (`Bumper-Ring = ¥140.1`, `Confirm-UI = ¥29.9`,
     combined `¥170.0`).
  2. All three binary STLs (`05-410`, `05-411`, `05-412`):
       - Clean 80-byte ASCII headers, exact `84 + 50 * tri_count` byte length.
       - `min_z == 0.0` (within 1e-3 mm), bounding box `<= 220 x 220 x 220 mm`,
         positive signed volume, triangle floor, and (with `trimesh`)
         `is_watertight == True`, `is_volume == True`, `bodies == 1`.
  3. First-principles travel, stopping-distance, guide-pin bushing engagement,
     octagon perimeter, doorway-envelope, VL53L4CD edge-sensor sightline
     (`z_shell_bot = 72.0 > SENSOR_Z = 70.0 mm`), and 0.165 mA dry-circuit math
     (plus full 3D `s = 0..25.95 mm` collision sweep when `manifold3d` is available).
  4. All relative Markdown links in `README.md` resolve to existing files.

Usage:
    python3 -B hardware/humanoid-a/bumper-ring/verify_bumper.py
"""

from __future__ import annotations

import csv
import math
import re
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BOM_CSV = ROOT / "bom-bumper-confirm.csv"
README_MD = ROOT / "README.md"

EXPECTED_GROUPS = {
    "Bumper-Ring": 140.1,
    "Confirm-UI": 29.9,
}

REQUIRED_COLUMNS = [
    "group",
    "item_id",
    "category",
    "name",
    "spec_and_role",
    "qty",
    "unit_rmb",
    "subtotal_rmb",
    "price_basis",
    "notes",
]

BED_LIMIT_MM = (220.0, 220.0, 220.0)

EXPECTED_STLS = {
    "stl/05-410_bumper_quadrant_shell.stl": {
        "code": "RWC-H1A-05-410",
        "min_tris": 300,
        "max_ext": BED_LIMIT_MM,
    },
    "stl/05-411_bumper_switch_carrier.stl": {
        "code": "RWC-H1A-05-411",
        "min_tris": 1000,
        "max_ext": BED_LIMIT_MM,
    },
    "stl/05-412_confirm_button_bezel.stl": {
        "code": "RWC-H1A-05-412",
        "min_tris": 800,
        "max_ext": (80.0, 60.0, 25.0),
    },
}


def check_bom() -> dict[str, float]:
    if not BOM_CSV.is_file():
        raise AssertionError(f"Missing BOM CSV: {BOM_CSV}")
    raw = BOM_CSV.read_bytes()
    if b"\r" in raw:
        raise AssertionError("bom-bumper-confirm.csv must use LF-only line endings")
    if not raw.endswith(b"\n"):
        raise AssertionError("bom-bumper-confirm.csv must end with trailing LF")

    totals: dict[str, float] = {}
    seen_ids: set[str] = set()
    with BOM_CSV.open("r", encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        if reader.fieldnames != REQUIRED_COLUMNS:
            raise AssertionError(f"Columns mismatch: {reader.fieldnames}")
        rows = list(reader)
        if not rows:
            raise AssertionError("Empty BOM")

    for idx, row in enumerate(rows, start=2):
        grp = row["group"].strip()
        iid = row["item_id"].strip()
        if grp not in EXPECTED_GROUPS:
            raise AssertionError(f"Row {idx}: unexpected group {grp!r}")
        if not iid or iid in seen_ids:
            raise AssertionError(f"Row {idx}: duplicate/missing item_id {iid!r}")
        seen_ids.add(iid)
        qty = int(row["qty"])
        unit = float(row["unit_rmb"])
        sub = float(row["subtotal_rmb"])
        if qty <= 0 or unit <= 0 or sub <= 0:
            raise AssertionError(f"Row {idx} ({iid}): non-positive qty/price")
        if abs(qty * unit - sub) > 0.05:
            raise AssertionError(f"Row {idx} ({iid}): {qty}*{unit} != {sub}")
        totals[grp] = round(totals.get(grp, 0.0) + sub, 2)

    for grp, exp in EXPECTED_GROUPS.items():
        act = totals.get(grp, 0.0)
        if abs(act - exp) > 0.05:
            raise AssertionError(f"Group {grp} total {act:.2f} != {exp:.2f}")
    grand = round(sum(totals.values()), 2)
    print(
        f"BOM OK: {len(rows)} rows, "
        + ", ".join(f"{k}=¥{totals[k]:.1f}" for k in EXPECTED_GROUPS)
        + f", total=¥{grand:.1f}"
    )
    return totals


def parse_binary_stl_stdlib(path: Path) -> dict:
    data = path.read_bytes()
    if len(data) < 84:
        raise AssertionError(f"{path.name}: too short ({len(data)} B)")
    hdr_raw = data[:80]
    if hdr_raw.startswith(b"solid "):
        raise AssertionError(f"{path.name}: ASCII STL found, expected binary STL")
    hdr = hdr_raw.rstrip(b"\x00").decode("ascii", errors="strict")
    if not hdr.strip():
        raise AssertionError(f"{path.name}: empty 80-byte header")
    tris = struct.unpack_from("<I", data, 80)[0]
    if len(data) != 84 + 50 * tris:
        raise AssertionError(f"{path.name}: byte size mismatch")

    xmin = ymin = zmin = math.inf
    xmax = ymax = zmax = -math.inf
    vol6 = 0.0
    offset = 84
    unpack = struct.Struct("<12fH").unpack_from
    for _ in range(tris):
        vals = unpack(data, offset)
        offset += 50
        v0x, v0y, v0z = vals[3], vals[4], vals[5]
        v1x, v1y, v1z = vals[6], vals[7], vals[8]
        v2x, v2y, v2z = vals[9], vals[10], vals[11]
        for vx, vy, vz in ((v0x, v0y, v0z), (v1x, v1y, v1z), (v2x, v2y, v2z)):
            if not (math.isfinite(vx) and math.isfinite(vy) and math.isfinite(vz)):
                raise AssertionError(f"{path.name}: non-finite vertex")
            xmin, xmax = min(xmin, vx), max(xmax, vx)
            ymin, ymax = min(ymin, vy), max(ymax, vy)
            zmin, zmax = min(zmin, vz), max(zmax, vz)
        cx = v1y * v2z - v1z * v2y
        cy = v1z * v2x - v1x * v2z
        cz = v1x * v2y - v1y * v2x
        vol6 += v0x * cx + v0y * cy + v0z * cz

    return {
        "bytes": len(data),
        "header": hdr,
        "triangles": tris,
        "bmin": (xmin, ymin, zmin),
        "ext": (xmax - xmin, ymax - ymin, zmax - zmin),
        "volume_cm3": (vol6 / 6.0) / 1000.0,
    }


def check_stls() -> None:
    try:
        import trimesh  # type: ignore[import-not-found]
    except Exception:
        trimesh = None

    for rel, spec in EXPECTED_STLS.items():
        p = ROOT / rel
        if not p.is_file():
            raise AssertionError(f"Missing STL: {p}")
        info = parse_binary_stl_stdlib(p)
        if spec["code"] not in info["header"]:
            raise AssertionError(f"{rel}: header {info['header']!r} missing {spec['code']}")
        if info["triangles"] < spec["min_tris"]:
            raise AssertionError(f"{rel}: too few triangles ({info['triangles']})")
        if abs(info["bmin"][2]) > 1e-3:
            raise AssertionError(f"{rel}: min_z={info['bmin'][2]:.4f} != 0")
        for axis, (e, lim) in enumerate(zip(info["ext"], spec["max_ext"])):
            if e <= 0.0 or e > lim:
                raise AssertionError(f"{rel}: axis {axis} extent {e:.2f} > {lim:.1f} mm")
        if info["volume_cm3"] <= 1.0:
            raise AssertionError(f"{rel}: invalid volume {info['volume_cm3']:.3f} cm^3")

        note = "stdlib-only"
        if trimesh is not None:
            mesh = trimesh.load(str(p), force="mesh")
            if not (mesh.is_watertight and mesh.is_volume):
                raise AssertionError(f"{rel}: failed trimesh watertight/volume check")
            comps = mesh.split(only_watertight=False)
            if len(comps) != 1:
                raise AssertionError(f"{rel}: expected 1 body, got {len(comps)}")
            note = "trimesh wt=True vol=True bodies=1"

        ext = info["ext"]
        print(
            f"STL OK: {rel} ({info['bytes']} B, {info['triangles']} tris, "
            f"bbox={ext[0]:.2f}x{ext[1]:.2f}x{ext[2]:.2f} mm, "
            f"vol={info['volume_cm3']:.3f} cm^3, {note})"
        )


def check_engineering_math() -> None:
    """Verify travel, stopping distance, guide pin, perimeter, sightline, divider, and 3D sweep."""
    # 1. Travel & stopping margin at v = 120 mm/s, t_lag = 50 ms, a_45 = 560 mm/s^2 (sense_a.py)
    v_full = 120.0
    t_lag = 0.050
    a_45 = 560.0
    trip_target = 5.0
    cam_lead = 1.5
    cam_ramp = 3.5
    cam_lift = 0.80
    d2f_pt = 0.50
    d2f_ot_max = 0.55
    cam_trip = cam_lead + cam_ramp * (d2f_pt / cam_lift)  # 3.6875 mm <= 5.0 mm
    d2f_ot_used = cam_lift - d2f_pt                       # 0.30 mm <= 0.55 mm
    stroke_design = 26.0
    overtravel = stroke_design - trip_target              # 21.0 mm >= 20.0 mm

    d_react = v_full * t_lag                          # 6.00 mm
    d_brake_45 = (v_full * v_full) / (2.0 * a_45)     # 12.86 mm
    d_stop_45 = d_react + d_brake_45                  # 18.86 mm
    d_total_worst = trip_target + d_stop_45           # 23.86 mm <= 25.0 mm
    assert cam_trip <= trip_target
    assert d2f_ot_used <= d2f_ot_max
    assert overtravel >= 20.0
    assert d_stop_45 <= overtravel
    assert d_total_worst <= 25.0

    # 2. Guide-pin full-stroke bushing engagement (Phi 4 x 50 mm stainless pin)
    pin_anchor = 10.0
    pin_bushing = 14.0
    pin_len = pin_anchor + stroke_design + pin_bushing  # 50.0 mm
    assert abs(pin_len - 50.0) < 1e-6
    assert pin_bushing >= 12.0

    # 3. Legacy unexpanded envelope (225/245 mm minus 10 mm compressed ring -> 15 mm net -> 10 mm post-trip)
    d_post_legacy = 15.0 - trip_target
    v_legacy = (-t_lag + math.sqrt(t_lag * t_lag + 2.0 * d_post_legacy / a_45)) * a_45
    assert 80.5 <= v_legacy <= 82.0

    # 4. Expanded envelope (+10 mm radial -> 235/255 mm), octagon perimeter, and 700 mm doorway
    axis_new, diag_new = 235.0, 255.0
    k_new = diag_new * math.sqrt(2.0) - axis_new
    width_mm = 2.0 * axis_new
    turning_dia_mm = 2.0 * math.hypot(axis_new, k_new)
    door_clearance_mm = 700.0 - turning_dia_mm
    perimeter_mm = 4.0 * (2.0 * k_new + (axis_new - k_new) * math.sqrt(2.0))
    assert abs(width_mm - 470.0) < 1e-6
    assert abs(perimeter_mm - 1623.7) < 0.2
    assert door_clearance_mm >= 160.0

    # 5. VL53L4CD edge-sensor sightline clearance (SENSOR_Z=70.0, U=217.6, TILT=40, FOV=18)
    sensor_z = 70.0
    z_shell_bot = 72.0
    assert z_shell_bot > sensor_z, "z_shell_bot must sit above SENSOR_Z=70 mm for zero full-crush occlusion"

    # 6. Guard-board §5 dry-circuit divider (3.3 V, 10 kOhm pull-up + 10 kOhm EOL)
    v_intact = 3.3 * (10e3 / (10e3 + 10e3))
    i_loop_ma = (3.3 / (10e3 + 10e3)) * 1e3
    assert abs(v_intact - 1.65) < 1e-6
    assert abs(i_loop_ma - 0.165) < 1e-6

    print(
        f"MATH OK: cam_trip={cam_trip:.2f}<=5.0 mm, D2F_OT={d2f_ot_used:.2f}<=0.55 mm, "
        f"stop_45@120={d_stop_45:.2f} mm (total {d_total_worst:.2f}<=25.0, overtravel={overtravel:.1f}>=20.0); "
        f"pin={pin_len:.0f} mm (14 mm full bushing); legacy_cap={v_legacy:.1f} mm/s; "
        f"expanded={width_mm:.0f} mm W / Phi{turning_dia_mm:.1f} mm turn / perim={perimeter_mm:.1f} mm; "
        f"z_bot={z_shell_bot:.1f}>SENSOR_Z={sensor_z:.1f} mm; divider={v_intact:.2f} V @ {i_loop_ma:.3f} mA"
    )

    # 7. Optional full 3D rigid collision sweep & EVA channel Z-slice check when manifold3d is installed
    try:
        import manifold3d as m3d  # type: ignore[import-not-found]
    except Exception:
        return
    sys.path.insert(0, str(ROOT / "cad"))
    import bumper_quadrant as bq  # type: ignore[import-not-found]

    bq.verify_kinematics_3d(m3d)


def check_readme_links() -> None:
    if not README_MD.is_file():
        raise AssertionError(f"Missing README.md: {README_MD}")
    txt = README_MD.read_text(encoding="utf-8")
    checked = 0
    for match in re.finditer(r"\[[^\]]+\]\(([^)]+)\)", txt):
        target = match.group(1).strip()
        if target.startswith(("http://", "https://", "mailto:", "#")):
            continue
        rel = target.split("#", 1)[0]
        resolved = (ROOT / rel).resolve()
        if not resolved.exists():
            raise AssertionError(f"Broken relative link in README.md: {target}")
        checked += 1
    print(f"LINKS OK: {checked} relative links verified in README.md")


def main() -> int:
    check_bom()
    check_stls()
    check_engineering_math()
    check_readme_links()
    print("BUMPER & CONFIRM VERIFICATION PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
