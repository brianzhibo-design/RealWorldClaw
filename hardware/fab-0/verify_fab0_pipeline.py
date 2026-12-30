#!/usr/bin/env python3
"""End-to-end verification pipeline for RWC Fab-0 12-part self-replicating CoreXY printer.

Verifies:
  1. `fab0_spec.json` safety envelope (`power_supply_v <= 48V`), CoreXY `220x220x220` bounds,
     open Klipper+Moonraker stack, itemized BOM math ($240-$290), all 12 printable structural
     organs, and exact self-replication mass / print hours / Filament-0 PET bottle equivalence.
  2. Binary STL compilation for all 12 organs, independent binary STL disk parsing (header,
     exact byte length `84 + 50*N`, triangle count > 0, non-zero positive volume, exact mm
     bounds, zero degenerate triangles, 0 non-manifold edges, single connected solid, chiral
     mirror distinctness for L/R pairs), `rwap.catalog.v1` JSON Schema & manifest integrity,
     and bit-for-bit SHA-256 determinism across 2 independent runs.
  3. Deterministic Klipper `printer.cfg` & `moonraker.conf` generation, parsed config audit
     (`kinematics=corexy`, `220x220x220` bounds, `max_temp <= 260/100`, `[verify_heater extruder]`
     and `[verify_heater heater_bed]`, `[safe_z_home]`, loopback/LAN ACL, local MJPEG webcam,
     zero remote cloud URLs), plus fail-closed negative safety tests.
  4. `ASSEMBLY_GUIDE.md` presence and mandatory engineering safety sections.
"""
from __future__ import annotations

import argparse
import configparser
import copy
import hashlib
import json
import math
import pathlib
import re
import struct
import sys
import tempfile
from collections import Counter
from typing import Any

sys.dont_write_bytecode = True

HERE = pathlib.Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import compile_fab0_parts as fab0_cad  # noqa: E402
import generate_klipper_cfg as fab0_cfg  # noqa: E402

SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
UTC_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$")
ARTIFACT_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{1,63}$")

EXPECTED_FILENAMES = [
    "fab0_corner_gusset_2020.stl",
    "fab0_xy_motor_mount.stl",
    "fab0_mgn12_carriage.stl",
    "fab0_spool_arm.stl",
    "fab0_front_idler_left.stl",
    "fab0_front_idler_right.stl",
    "fab0_xy_joiner_left.stl",
    "fab0_xy_joiner_right.stl",
    "fab0_z_motor_mount.stl",
    "fab0_z_nut_block.stl",
    "fab0_toolhead_duct_24v.stl",
    "fab0_mcu_din_mount.stl",
]

MIRRORED_PAIRS = [
    ("fab0_front_idler_left.stl", "fab0_front_idler_right.stl"),
    ("fab0_xy_joiner_left.stl", "fab0_xy_joiner_right.stl"),
]


def parse_and_verify_binary_stl(path: pathlib.Path) -> dict[str, Any]:
    """Independently parse a binary STL from disk and check header, bounds, volume, and manifold."""
    raw = path.read_bytes()
    assert len(raw) >= 84, f"{path.name}: file too small ({len(raw)} bytes)"
    header = raw[:80]
    assert not header.lower().startswith(b"solid "), (
        f"{path.name}: binary STL header must not start with 'solid '"
    )

    (tri_count,) = struct.unpack_from("<I", raw, 80)
    assert tri_count > 0, f"{path.name}: triangle_count must be > 0"
    expected_bytes = 84 + 50 * tri_count
    assert len(raw) == expected_bytes, f"{path.name}: byte size {len(raw)} != {expected_bytes}"

    min_x = min_y = min_z = math.inf
    max_x = max_y = max_z = -math.inf
    signed_vol_6 = 0.0
    degenerate = 0
    directed_edges: Counter[tuple[tuple[int, int, int], tuple[int, int, int]]] = Counter()
    vert_ids: dict[tuple[int, int, int], int] = {}
    parent: list[int] = []

    def q(v: tuple[float, float, float]) -> tuple[int, int, int]:
        return (int(round(v[0] * 1000)), int(round(v[1] * 1000)), int(round(v[2] * 1000)))

    def get_vid(qv: tuple[int, int, int]) -> int:
        idx = vert_ids.get(qv)
        if idx is None:
            idx = len(parent)
            vert_ids[qv] = idx
            parent.append(idx)
        return idx

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[ra] = rb

    offset = 84
    for _ in range(tri_count):
        nx, ny, nz, x0, y0, z0, x1, y1, z1, x2, y2, z2, attr = struct.unpack_from(
            "<12fH", raw, offset
        )
        offset += 50
        assert attr == 0, f"{path.name}: unexpected STL attribute byte count {attr}"
        assert all(
            math.isfinite(val) for val in (nx, ny, nz, x0, y0, z0, x1, y1, z1, x2, y2, z2)
        ), f"{path.name}: non-finite float in STL"

        for px, py, pz in ((x0, y0, z0), (x1, y1, z1), (x2, y2, z2)):
            min_x, max_x = min(min_x, px), max(max_x, px)
            min_y, max_y = min(min_y, py), max(max_y, py)
            min_z, max_z = min(min_z, pz), max(max_z, pz)

        ux, uy, uz = x1 - x0, y1 - y0, z1 - z0
        wx, wy, wz = x2 - x0, y2 - y0, z2 - z0
        cx, cy, cz = uy * wz - uz * wy, uz * wx - ux * wz, ux * wy - uy * wx
        if math.sqrt(cx * cx + cy * cy + cz * cz) <= 1e-7:
            degenerate += 1

        signed_vol_6 += (
            x0 * (y1 * z2 - z1 * y2)
            + y0 * (z1 * x2 - x1 * z2)
            + z0 * (x1 * y2 - y1 * x2)
        )
        qa, qb, qc = q((x0, y0, z0)), q((x1, y1, z1)), q((x2, y2, z2))
        directed_edges[(qa, qb)] += 1
        directed_edges[(qb, qc)] += 1
        directed_edges[(qc, qa)] += 1
        ia, ib, ic = get_vid(qa), get_vid(qb), get_vid(qc)
        union(ia, ib)
        union(ib, ic)

    bad_edges = sum(
        1 for (u, v), cnt in directed_edges.items() if cnt != 1 or directed_edges.get((v, u), 0) != 1
    )
    components = len({find(i) for i in range(len(parent))})
    volume_cm3 = (signed_vol_6 / 6.0) / 1000.0
    bounds_mm = [
        round(max_x - min_x, 3),
        round(max_y - min_y, 3),
        round(max_z - min_z, 3),
    ]
    assert degenerate == 0, f"{path.name}: found {degenerate} degenerate triangles"
    assert bad_edges == 0, f"{path.name}: found {bad_edges} non-manifold directed edges"
    assert components == 1, f"{path.name}: expected 1 connected solid component, got {components}"
    assert volume_cm3 > 0.0, f"{path.name}: non-positive volume {volume_cm3}"

    return {
        "filename": path.name,
        "bytes": len(raw),
        "sha256": hashlib.sha256(raw).hexdigest(),
        "triangle_count": tri_count,
        "connected_components": components,
        "bounds_mm": bounds_mm,
        "volume_cm3": round(volume_cm3, 3),
        "watertight": True,
    }


def verify_spec(spec: dict[str, Any]) -> dict[str, Any]:
    """Audit fab0_spec.json requirements, safety caps, 12 printable parts, mass/PET math, and BOM."""
    assert spec["printer_id"] == "RWC-FAB-0"
    assert spec["build_volume_mm"] == [220, 220, 220]
    assert spec["kinematics"] == "corexy"
    assert 0 < float(spec["power_supply_v"]) <= 48.0
    assert spec["power_supply_v"] == 24

    fw = spec["firmware"]
    assert fw["motion"] == "klipper"
    assert fw["api"] == "moonraker"
    assert fw["cloud_lock_in"] is False
    assert fw["camera_stream"] == "local_mjpeg"

    refs = spec.get("reference_projects") or []
    ref_repos = {r["repo"] for r in refs}
    required_refs = {
        "VoronDesign/Voron-0",
        "VoronDesign/Voron-Trident",
        "Kanrog/Rook-2020",
        "Positron3D/Positron",
    }
    assert required_refs.issubset(ref_repos), (
        f"Missing benchmark reference_projects: {required_refs - ref_repos}"
    )

    ps = spec["self_replication_print_settings"]
    assert abs(float(ps["nozzle_mm"]) - 0.4) < 1e-6
    assert abs(float(ps["layer_height_mm"]) - 0.2) < 1e-6
    assert int(ps["wall_loops"]) == 4
    assert int(ps["infill_percent"]) == 40
    assert ps["infill_pattern"] == "gyroid"
    assert ps["heat_set_insert_standard"]["spec"] == "M3x5x4"
    assert abs(float(ps["heat_set_insert_standard"]["cad_bore_mm"]) - 4.7) < 1e-6
    assert "SKR Pico" in spec["frame"]["mcu_board"]["recommended_option"]

    safety = spec["safety_limits"]
    assert safety["max_nozzle_temp_c"] == 260 and safety["max_nozzle_temp_c"] <= 260
    assert safety["max_bed_temp_c"] == 100 and safety["max_bed_temp_c"] <= 100
    assert safety["thermal_runaway_check_gain_time_s"] == 20
    assert safety["max_voltage_v"] == 24 and safety["max_voltage_v"] <= 48
    assert safety["mains_ac_on_moving_gantry"] is False

    parts = spec["printable_self_replication_parts"]
    assert len(parts) == len(EXPECTED_FILENAMES) == 12
    got_files = [p["filename"] for p in parts]
    assert got_files == EXPECTED_FILENAMES, f"Unexpected printable parts list: {got_files}"

    sum_pieces = 0
    sum_mass_g = 0.0
    sum_time_min = 0
    for p in parts:
        assert p["material"] in {"PETG", "ABS"}, p
        mass = float(p["target_mass_g"])
        t_min = int(p["print_time_min"])
        qty = int(p["quantity_per_printer"])
        assert mass > 0 and t_min > 0 and qty > 0, p
        assert abs(float(p["mating_tolerance_mm"]) - 0.20) < 1e-6
        sum_pieces += qty
        sum_mass_g = round(sum_mass_g + round(mass * qty, 2), 2)
        sum_time_min += t_min * qty

    summary = spec.get("self_replication_summary") or {}
    assert int(summary["unique_printable_parts"]) == 12
    assert int(summary["total_printed_pieces"]) == sum_pieces
    assert abs(float(summary["total_printable_mass_g"]) - sum_mass_g) < 1e-2, (
        f"Spec summary mass {summary['total_printable_mass_g']} != sum {sum_mass_g}"
    )
    assert int(summary["total_print_time_min"]) == sum_time_min
    expected_hours = round(sum_time_min / 60.0, 2)
    assert abs(float(summary["estimated_print_hours"]) - expected_hours) < 1e-2
    bottle_yield = float(summary["filament0_pet_bottle_yield_g"])
    assert abs(bottle_yield - 22.0) < 1e-6
    expected_bottles = round(sum_mass_g / bottle_yield, 2)
    assert abs(float(summary["pet_bottles_equivalent"]) - expected_bottles) < 1e-2
    assert int(summary["pet_bottles_recommended_ceil"]) == math.ceil(sum_mass_g / bottle_yield)

    bom = spec["bom"]
    assert len(bom) >= 10
    computed_total = 0.0
    for item in bom:
        qty = int(item["quantity"])
        unit = float(item["unit_cost_usd"])
        line = float(item["line_total_usd"])
        assert qty > 0 and unit > 0
        assert abs(round(qty * unit, 2) - line) < 1e-6, item
        computed_total = round(computed_total + line, 2)

    declared_total = round(float(spec["bom_total_usd"]), 2)
    assert abs(computed_total - declared_total) < 1e-6, (
        f"BOM sum {computed_total} != declared {declared_total}"
    )
    assert 240.0 <= declared_total <= 290.0, f"BOM total ${declared_total} outside $240-$290 target"

    return {
        "printer_id": spec["printer_id"],
        "version": spec["version"],
        "build_volume_mm": spec["build_volume_mm"],
        "kinematics": spec["kinematics"],
        "power_supply_v": spec["power_supply_v"],
        "bom_line_items": len(bom),
        "bom_total_usd": declared_total,
        "printable_part_count": len(parts),
        "total_printed_pieces": sum_pieces,
        "total_printable_mass_g": sum_mass_g,
        "estimated_print_hours": expected_hours,
        "pet_bottles_equivalent": expected_bottles,
    }


def verify_rwap_manifest(
    manifest: dict[str, Any],
    parsed_stls: dict[str, dict[str, Any]],
    spec: dict[str, Any],
) -> None:
    """Validate fab0_artifacts_manifest.json strictly against rwap.catalog.v1 contract."""
    assert manifest.get("ok") is True
    assert manifest.get("schema") == "rwap.catalog.v1"
    assert "artifact_id" not in manifest, "Catalog root must not define artifact_id"
    assert UTC_RE.match(str(manifest.get("generated_at", ""))), manifest.get("generated_at")

    artifacts = manifest.get("artifacts")
    assert isinstance(artifacts, list) and len(artifacts) == 12
    spec_by_file = {p["filename"]: p for p in spec["printable_self_replication_parts"]}

    for art in artifacts:
        assert art["schema"] == "rwap.physical_artifact.v1"
        assert ARTIFACT_ID_RE.match(art["artifact_id"]), art["artifact_id"]
        assert "artifacts" not in art
        assert art["representation_class"] == "physical_truth"
        assert art["truth_layer"] == "stl_3d_cad"
        assert art["is_non_physical_metaphor"] is False
        assert art["verification_state"] == "DESIGN_CAD"
        assert SHA256_RE.match(art["sha256"]), art["sha256"]
        assert len(art["bounds_mm"]) == 3 and all(0 < float(b) <= 5000 for b in art["bounds_mm"])
        assert art["watertight"] is True
        assert float(art["volume_cm3"]) > 0.0

        prov = art["provenance"]
        assert len(str(prov.get("source", ""))) >= 2
        assert len(str(prov.get("generator", ""))) >= 2
        assert prov.get("work_order_id") is None
        assert prov.get("metrology_evidence_sha256") is None

        disk = parsed_stls[art["filename"]]
        spec_part = spec_by_file[art["filename"]]
        assert art["sha256"] == disk["sha256"], f"SHA-256 mismatch for {art['filename']}"
        assert art["bytes"] == disk["bytes"]
        assert art["triangle_count"] == disk["triangle_count"]
        assert abs(float(art["estimated_mass_g"]) - float(spec_part["target_mass_g"])) <= 0.05, (
            f"Mass drift for {art['filename']}: {art['estimated_mass_g']} vs {spec_part['target_mass_g']}"
        )
        for got, exp in zip(disk["bounds_mm"], art["bounds_mm"]):
            assert abs(got - float(exp)) < 1e-2, (
                f"Bounds mismatch for {art['filename']}: {got} vs {exp}"
            )

    # Verify mirrored L/R pairs share exact dimensions & volume but have distinct chiral meshes
    for left_f, right_f in MIRRORED_PAIRS:
        left = parsed_stls[left_f]
        right = parsed_stls[right_f]
        assert left["bounds_mm"] == right["bounds_mm"], f"Mirror bounds mismatch: {left_f}/{right_f}"
        assert abs(left["volume_cm3"] - right["volume_cm3"]) < 1e-3
        assert left["triangle_count"] == right["triangle_count"]
        assert left["sha256"] != right["sha256"], (
            f"Mirrored pair {left_f}/{right_f} must be chiral (distinct SHA-256), not identical copies"
        )

    # Verify kit_summary parity between manifest and fab0_spec.json
    ks = manifest.get("kit_summary") or {}
    ss = spec["self_replication_summary"]
    assert int(ks["unique_printable_parts"]) == 12
    assert int(ks["total_printed_pieces"]) == int(ss["total_printed_pieces"])
    assert abs(float(ks["total_printable_mass_g"]) - float(ss["total_printable_mass_g"])) < 1e-2
    assert int(ks["total_print_time_min"]) == int(ss["total_print_time_min"])
    assert abs(float(ks["estimated_print_hours"]) - float(ss["estimated_print_hours"])) < 1e-2
    assert abs(float(ks["pet_bottles_equivalent"]) - float(ss["pet_bottles_equivalent"])) < 1e-2
    assert int(ks["pet_bottles_recommended_ceil"]) == int(ss["pet_bottles_recommended_ceil"])


def verify_assembly_guide() -> dict[str, Any]:
    """Verify ASSEMBLY_GUIDE.md exists and documents required mechanical & safety procedures."""
    guide_path = HERE / "ASSEMBLY_GUIDE.md"
    assert guide_path.is_file(), "Missing hardware/fab-0/ASSEMBLY_GUIDE.md"
    text = guide_path.read_text(encoding="utf-8")
    required_markers = [
        "0.5 mm",
        "M3×5×4",
        "GT2",
        "24V DC",
        "<= 48V",
        "verify_heater",
        "STEPPER_BUZZ",
        "PID_CALIBRATE",
        "Filament-0",
    ]
    for marker in required_markers:
        assert marker in text, f"ASSEMBLY_GUIDE.md missing required section/marker: {marker!r}"
    for filename in EXPECTED_FILENAMES:
        assert filename in text, f"ASSEMBLY_GUIDE.md missing STL reference: {filename}"
    return {"path": guide_path.name, "bytes": len(text.encode("utf-8")), "verified": True}


def verify_klipper_and_moonraker(cfg_dir: pathlib.Path, spec: dict[str, Any]) -> dict[str, Any]:
    """Parse and audit generated Klipper printer.cfg and Moonraker moonraker.conf."""
    printer_cfg_path = cfg_dir / "printer.cfg"
    moonraker_path = cfg_dir / "moonraker.conf"
    assert printer_cfg_path.is_file()
    assert moonraker_path.is_file()

    pc = configparser.ConfigParser(inline_comment_prefixes=("#", ";"), allow_no_value=True)
    pc.read_string(printer_cfg_path.read_text(encoding="utf-8"))

    assert pc.get("printer", "kinematics").strip() == "corexy"
    for axis, bound in zip(("stepper_x", "stepper_y", "stepper_z"), spec["build_volume_mm"]):
        assert int(float(pc.get(axis, "position_max"))) == int(bound)
        assert int(float(pc.get(axis, "position_min"))) == 0

    assert pc.has_section("mcu") and "REPLACE_WITH_ACTUAL_SERIAL" in pc.get("mcu", "serial")
    assert pc.has_section("safe_z_home")
    hx, hy = (float(v.strip()) for v in pc.get("safe_z_home", "home_xy_position").split(","))
    assert 0.0 < hx < 220.0 and 0.0 < hy < 220.0

    nozzle_max = float(pc.get("extruder", "max_temp"))
    bed_max = float(pc.get("heater_bed", "max_temp"))
    assert 0.0 < nozzle_max <= 260.0
    assert 0.0 < bed_max <= 100.0

    assert pc.has_section("verify_heater extruder")
    assert pc.has_section("verify_heater heater_bed")
    ext_gain_t = float(pc.get("verify_heater extruder", "check_gain_time"))
    bed_gain_t = float(pc.get("verify_heater heater_bed", "check_gain_time"))
    assert 0.0 < ext_gain_t <= 20.0
    assert 0.0 < bed_gain_t <= 20.0
    assert float(pc.get("verify_heater extruder", "heating_gain")) > 0.0
    assert float(pc.get("verify_heater heater_bed", "heating_gain")) > 0.0

    moonraker_text = moonraker_path.read_text(encoding="utf-8")
    assert "https://" not in moonraker_text, "moonraker.conf must not configure remote cloud URLs"
    assert "0.0.0.0/0" not in moonraker_text, "moonraker.conf must not allow global WAN wildcard ACL"

    mc = configparser.ConfigParser(inline_comment_prefixes=("#", ";"), allow_no_value=True)
    mc.read_string(moonraker_text)
    trusted = [
        line.strip() for line in mc.get("authorization", "trusted_clients").splitlines() if line.strip()
    ]
    assert "127.0.0.0/8" in trusted and "192.168.0.0/16" in trusted
    assert mc.has_section("webcam fab0_chamber")
    stream_url = mc.get("webcam fab0_chamber", "stream_url")
    assert stream_url.startswith("http://127.0.0.1:") and "action=stream" in stream_url

    # Fail-closed negative checks: reject >48V DC and >260C nozzle / >100C bed
    bad_v = copy.deepcopy(spec)
    bad_v["power_supply_v"] = 110
    try:
        fab0_cfg.validate_spec_safety(bad_v)
    except ValueError:
        pass
    else:
        raise AssertionError("Expected >48V spec to fail closed")

    bad_temp = copy.deepcopy(spec)
    bad_temp["safety_limits"]["max_nozzle_temp_c"] = 310
    try:
        fab0_cfg.validate_spec_safety(bad_temp)
    except ValueError:
        pass
    else:
        raise AssertionError("Expected >260C nozzle spec to fail closed")

    return {
        "kinematics": "corexy",
        "bounds_mm": spec["build_volume_mm"],
        "extruder_max_temp_c": int(nozzle_max),
        "heater_bed_max_temp_c": int(bed_max),
        "verify_heater_extruder_gain_time_s": int(ext_gain_t),
        "verify_heater_bed_gain_time_s": int(bed_gain_t),
        "moonraker_trusted_cidr_count": len(trusted),
        "moonraker_local_mjpeg_stream": stream_url,
        "fail_closed_negative_tests_passed": True,
    }


def run_fab0_pipeline(out_dir: pathlib.Path | None = None) -> dict[str, Any]:
    spec_path = HERE / "fab0_spec.json"
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    spec_summary = verify_spec(spec)
    guide_summary = verify_assembly_guide()

    if out_dir is not None:
        out_dir.mkdir(parents=True, exist_ok=True)
        return _execute_in_root(spec, spec_path, spec_summary, guide_summary, out_dir)
    with tempfile.TemporaryDirectory(prefix="rwc-fab0-") as td:
        return _execute_in_root(spec, spec_path, spec_summary, guide_summary, pathlib.Path(td))


def _execute_in_root(
    spec: dict[str, Any],
    spec_path: pathlib.Path,
    spec_summary: dict[str, Any],
    guide_summary: dict[str, Any],
    root: pathlib.Path,
) -> dict[str, Any]:
    cad_run1 = root / "cad_run1"
    cad_run2 = root / "cad_run2"
    manifest_1 = fab0_cad.compile_fab0_parts(cad_run1, spec_path=spec_path)
    manifest_2 = fab0_cad.compile_fab0_parts(cad_run2, spec_path=spec_path)

    parsed_run1: dict[str, dict[str, Any]] = {}
    for filename in EXPECTED_FILENAMES:
        p1 = cad_run1 / filename
        p2 = cad_run2 / filename
        assert p1.is_file() and p2.is_file()
        info_1 = parse_and_verify_binary_stl(p1)
        info_2 = parse_and_verify_binary_stl(p2)
        assert info_1["sha256"] == info_2["sha256"], f"Non-deterministic STL hash for {filename}"
        parsed_run1[filename] = info_1

    m1_hash = hashlib.sha256((cad_run1 / "fab0_artifacts_manifest.json").read_bytes()).hexdigest()
    m2_hash = hashlib.sha256((cad_run2 / "fab0_artifacts_manifest.json").read_bytes()).hexdigest()
    assert m1_hash == m2_hash, "Non-deterministic fab0_artifacts_manifest.json"
    verify_rwap_manifest(manifest_1, parsed_run1, spec)
    assert manifest_1 == manifest_2

    cfg_run1 = root / "cfg_run1"
    cfg_run2 = root / "cfg_run2"
    cfg_rep_1 = fab0_cfg.generate_klipper_configs(cfg_run1, spec_path=spec_path)
    cfg_rep_2 = fab0_cfg.generate_klipper_configs(cfg_run2, spec_path=spec_path)
    assert cfg_rep_1["files"]["printer.cfg"]["sha256"] == cfg_rep_2["files"]["printer.cfg"]["sha256"]
    assert (
        cfg_rep_1["files"]["moonraker.conf"]["sha256"]
        == cfg_rep_2["files"]["moonraker.conf"]["sha256"]
    )
    klipper_audit = verify_klipper_and_moonraker(cfg_run1, spec)

    return {
        "ok": True,
        "spec": spec_summary,
        "assembly_guide": guide_summary,
        "cad": {
            "manifest_schema": manifest_1["schema"],
            "manifest_sha256": m1_hash,
            "sha256_deterministic_across_2_runs": True,
            "kit_summary": manifest_1["kit_summary"],
            "parts": parsed_run1,
        },
        "firmware_configs": {
            "sha256_deterministic_across_2_runs": True,
            "printer_cfg_sha256": cfg_rep_1["files"]["printer.cfg"]["sha256"],
            "moonraker_conf_sha256": cfg_rep_1["files"]["moonraker.conf"]["sha256"],
            "audit": klipper_audit,
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Verify RWC Fab-0 spec, all 12 deterministic watertight CAD STLs, "
            "assembly guide, and Klipper/Moonraker configs."
        )
    )
    parser.add_argument(
        "--out-dir",
        type=pathlib.Path,
        default=None,
        help="Optional directory to persist compiled STLs, manifest, and Klipper configs",
    )
    args = parser.parse_args(argv)
    report = run_fab0_pipeline(out_dir=args.out_dir)
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
