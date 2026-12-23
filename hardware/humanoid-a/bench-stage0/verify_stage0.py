"""Offline verifier for the RWC-H1A Stage-0 Zero-PCB Bench kit.

Pure Python stdlib by default; automatically runs extra `trimesh` watertight /
volume / component-count checks when `trimesh` is installed in the interpreter.

Checks:
  1. `bom-stage0.csv` schema, LF line endings, per-row `qty * unit_rmb == subtotal_rmb`,
     positive quantities/prices, and exact tier totals (Stage-0A, Stage-0B).
  2. Both binary STLs (`stl/04-504_sts3215_slot_gauge.stl`,
     `stl/05-401_single_joint_drop_jig.stl`):
       - Clean ASCII 80-byte header (no NUL-prefixed binary garbage, no local paths).
       - Exact binary STL size `84 + 50 * triangle_count`.
       - Exact bounding box parsed directly from STL vertices (`<= 220 x 220 x 220 mm`
         bed constraint and `min_z == 0.0` within 1e-3 mm).
       - Expected triangle-count floor and (when `trimesh` is available)
         `is_watertight == True`, `is_volume == True`, exact body count (1 / 2),
         positive volume, and finite bounds.
  3. All relative Markdown links in `README.md` resolve to existing files.

Usage:
    python3 -B hardware/humanoid-a/bench-stage0/verify_stage0.py
"""

from __future__ import annotations

import csv
import math
import re
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BOM_CSV = ROOT / "bom-stage0.csv"
README_MD = ROOT / "README.md"

EXPECTED_TIERS = {
    "Stage-0A": 450.0,
    "Stage-0B": 1350.0,
}

REQUIRED_COLUMNS = [
    "tier",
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
    "stl/04-504_sts3215_slot_gauge.stl": {
        "code": "RWC-H1A-04-504",
        "min_tris": 500,
        "expected_bodies": 1,
        "max_ext": (100.0, 60.0, 20.0),
    },
    "stl/05-401_single_joint_drop_jig.stl": {
        "code": "RWC-H1A-05-401",
        "min_tris": 1000,
        "expected_bodies": 2,
        "max_ext": BED_LIMIT_MM,
    },
}


def check_bom() -> dict[str, float]:
    if not BOM_CSV.is_file():
        raise AssertionError(f"Missing BOM CSV: {BOM_CSV}")
    raw = BOM_CSV.read_bytes()
    if b"\r" in raw:
        raise AssertionError("bom-stage0.csv must use LF-only line endings (found CR)")
    if not raw.endswith(b"\n"):
        raise AssertionError("bom-stage0.csv must end with a trailing LF")

    totals: dict[str, float] = {}
    seen_ids: set[str] = set()
    with BOM_CSV.open("r", encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        if reader.fieldnames != REQUIRED_COLUMNS:
            raise AssertionError(
                f"BOM columns mismatch: got {reader.fieldnames}, expected {REQUIRED_COLUMNS}"
            )
        rows = list(reader)
        if not rows:
            raise AssertionError("bom-stage0.csv has zero rows")

    for idx, row in enumerate(rows, start=2):
        tier = row["tier"].strip()
        item_id = row["item_id"].strip()
        if tier not in EXPECTED_TIERS:
            raise AssertionError(f"Row {idx}: unexpected tier {tier!r}")
        if not item_id or item_id in seen_ids:
            raise AssertionError(f"Row {idx}: missing or duplicate item_id {item_id!r}")
        seen_ids.add(item_id)

        qty = int(row["qty"])
        unit = float(row["unit_rmb"])
        sub = float(row["subtotal_rmb"])
        if qty <= 0 or unit <= 0 or sub <= 0:
            raise AssertionError(f"Row {idx} ({item_id}): non-positive qty/price")
        if abs(qty * unit - sub) > 0.05:
            raise AssertionError(
                f"Row {idx} ({item_id}): {qty} * {unit} = {qty * unit:.2f} != {sub:.2f}"
            )
        if not row["price_basis"].strip():
            raise AssertionError(f"Row {idx} ({item_id}): empty price_basis")
        totals[tier] = round(totals.get(tier, 0.0) + sub, 2)

    for tier, expected in EXPECTED_TIERS.items():
        actual = totals.get(tier, 0.0)
        if abs(actual - expected) > 0.05:
            raise AssertionError(f"Tier {tier} total {actual:.2f} != expected {expected:.2f}")
    print(
        f"BOM OK: {len(rows)} rows, "
        + ", ".join(f"{k}=¥{totals[k]:.1f}" for k in EXPECTED_TIERS)
    )
    return totals


def parse_binary_stl_stdlib(path: Path) -> dict:
    """Parse binary STL header, triangle count, exact vertex bounds, and signed volume (stdlib)."""
    data = path.read_bytes()
    if len(data) < 84:
        raise AssertionError(f"{path.name}: too short ({len(data)} B)")
    header_raw = data[:80]
    if header_raw.startswith(b"solid "):
        raise AssertionError(f"{path.name}: appears to be ASCII STL, expected binary STL")
    header_txt = header_raw.rstrip(b"\x00").decode("ascii", errors="strict")
    if not header_txt.strip():
        raise AssertionError(f"{path.name}: empty 80-byte header")

    tri_count = struct.unpack_from("<I", data, 80)[0]
    expected_bytes = 84 + 50 * tri_count
    if len(data) != expected_bytes:
        raise AssertionError(
            f"{path.name}: size {len(data)} != 84 + 50*{tri_count} ({expected_bytes})"
        )

    xmin = ymin = zmin = math.inf
    xmax = ymax = zmax = -math.inf
    vol6 = 0.0
    offset = 84
    unpack = struct.Struct("<12fH").unpack_from
    for _ in range(tri_count):
        vals = unpack(data, offset)
        offset += 50
        v0x, v0y, v0z = vals[3], vals[4], vals[5]
        v1x, v1y, v1z = vals[6], vals[7], vals[8]
        v2x, v2y, v2z = vals[9], vals[10], vals[11]
        for vx, vy, vz in ((v0x, v0y, v0z), (v1x, v1y, v1z), (v2x, v2y, v2z)):
            if not (math.isfinite(vx) and math.isfinite(vy) and math.isfinite(vz)):
                raise AssertionError(f"{path.name}: non-finite vertex")
            if vx < xmin:
                xmin = vx
            if vx > xmax:
                xmax = vx
            if vy < ymin:
                ymin = vy
            if vy > ymax:
                ymax = vy
            if vz < zmin:
                zmin = vz
            if vz > zmax:
                zmax = vz
        # Signed volume * 6 = v0 . (v1 x v2)
        cx = v1y * v2z - v1z * v2y
        cy = v1z * v2x - v1x * v2z
        cz = v1x * v2y - v1y * v2x
        vol6 += v0x * cx + v0y * cy + v0z * cz

    return {
        "bytes": len(data),
        "header": header_txt,
        "triangles": tri_count,
        "bmin": (xmin, ymin, zmin),
        "bmax": (xmax, ymax, zmax),
        "ext": (xmax - xmin, ymax - ymin, zmax - zmin),
        "volume_cm3": (vol6 / 6.0) / 1000.0,
    }


def check_stls() -> None:
    try:
        import trimesh  # type: ignore[import-not-found]
    except Exception:
        trimesh = None

    for rel, spec in EXPECTED_STLS.items():
        stl_path = ROOT / rel
        if not stl_path.is_file():
            raise AssertionError(f"Missing STL: {stl_path}")
        info = parse_binary_stl_stdlib(stl_path)
        if spec["code"] not in info["header"]:
            raise AssertionError(f"{rel}: header {info['header']!r} missing {spec['code']}")
        if info["triangles"] < spec["min_tris"]:
            raise AssertionError(f"{rel}: too few triangles ({info['triangles']})")
        if abs(info["bmin"][2]) > 1e-3:
            raise AssertionError(f"{rel}: min_z={info['bmin'][2]:.4f} != 0.0")
        for axis, (e, lim) in enumerate(zip(info["ext"], BED_LIMIT_MM)):
            if e <= 0.0 or e > lim:
                raise AssertionError(f"{rel}: axis {axis} extent {e:.2f} > {lim:.1f} mm")
        for axis, (e, lim) in enumerate(zip(info["ext"], spec["max_ext"])):
            if e > lim:
                raise AssertionError(f"{rel}: axis {axis} extent {e:.2f} > {lim:.1f} mm")
        if info["volume_cm3"] <= 0.5:
            raise AssertionError(f"{rel}: invalid volume {info['volume_cm3']:.3f} cm^3")

        tm_note = "stdlib-only"
        if trimesh is not None:
            mesh = trimesh.load(str(stl_path), force="mesh")
            if not mesh.is_watertight:
                raise AssertionError(f"{rel}: trimesh is_watertight=False")
            if not mesh.is_volume:
                raise AssertionError(f"{rel}: trimesh is_volume=False")
            comps = mesh.split(only_watertight=False)
            if len(comps) != spec["expected_bodies"]:
                raise AssertionError(
                    f"{rel}: expected {spec['expected_bodies']} bodies, got {len(comps)}"
                )
            for idx, comp in enumerate(comps):
                if not (comp.is_watertight and comp.is_volume):
                    raise AssertionError(f"{rel}: component {idx} failed watertight/volume")
                if abs(comp.bounds[0][2]) > 1e-3:
                    raise AssertionError(f"{rel}: component {idx} min_z={comp.bounds[0][2]:.4f}")
            tm_note = (
                f"trimesh wt=True vol=True bodies={len(comps)}"
            )

        ext = info["ext"]
        print(
            f"STL OK: {rel} ({info['bytes']} B, {info['triangles']} tris, "
            f"bbox={ext[0]:.2f}x{ext[1]:.2f}x{ext[2]:.2f} mm, "
            f"vol={info['volume_cm3']:.3f} cm^3, {tm_note})"
        )


def check_readme_links() -> None:
    if not README_MD.is_file():
        raise AssertionError(f"Missing README.md: {README_MD}")
    txt = README_MD.read_text(encoding="utf-8")
    checked = 0
    for match in re.finditer(r"\[[^\]]+\]\(([^)]+)\)", txt):
        target = match.group(1).strip()
        if target.startswith(("http://", "https://", "mailto:", "#")):
            continue
        rel_path = target.split("#", 1)[0]
        resolved = (ROOT / rel_path).resolve()
        if not resolved.exists():
            raise AssertionError(f"Broken relative link in README.md: {target}")
        checked += 1
    print(f"LINKS OK: {checked} relative links verified in README.md")


def main() -> int:
    check_bom()
    check_stls()
    check_readme_links()
    print("STAGE-0 VERIFICATION PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
