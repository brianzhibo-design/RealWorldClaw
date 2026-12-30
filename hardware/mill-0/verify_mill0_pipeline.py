#!/usr/bin/env python3
"""End-to-end verification pipeline for RWC Mill-0 open-source desktop mini-CNC.

Verifies:
  1. `mill0_spec.json` clean-room attribution (`Milo v1.5`, `PrintNC Mini`, `MPCNC`, `grblHAL`),
     electrical safety (`power_supply_v <= 48V`, `spindle_max_voltage_v <= 48V`, zero mains AC),
     `180x150x65 mm` envelope fit for RWC Node-0 PCB (`54x38mm`) and 6061-T6 bracket (`64x46x28mm`)
     with clamping margin, itemized commodity BOM ($295-$340), and 4 structural parts.
  2. Binary STL compilation of all 4 structural parts (`compile_mill0_parts.py`), independent
     binary STL disk parsing (`84 + 50*N` bytes, 0 degenerate triangles, 0 non-manifold edges,
     positive signed volume, exact mm bounds), `rwap.catalog.v1` manifest integrity, and
     bit-for-bit SHA-256 determinism across 2 independent runs.
  3. Deterministic `grblhal_mill0.settings`, `pcb_isolation_profile.json`, and
     `alu_6061_profile.json` generation (`generate_grblhal_cfg.py`), parsed grblHAL safety
     audit (`$20=1` soft limits, `$21=1` hard limits, `$22=1` homing, `$30 <= 12000` RPM,
     `$130=180/$131=150/$132=65`, `$14` E-STOP + safety door interlock), machining profile
     safety bounds, 2-run SHA-256 determinism, and fail-closed negative safety tests.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import math
import pathlib
import re
import struct
import sys
import tempfile
from collections import Counter, defaultdict, deque
from typing import Any

sys.dont_write_bytecode = True

HERE = pathlib.Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[1]
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import compile_mill0_parts as mill0_cad  # noqa: E402
import generate_grblhal_cfg as mill0_cfg  # noqa: E402

SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
UTC_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$")
ARTIFACT_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{1,63}$")
SETTING_LINE_RE = re.compile(r"^\$(\d+)=([0-9]+(?:\.[0-9]+)?)$")

EXPECTED_PARTS: dict[str, list[float]] = {
    "mill0_spindle_clamp_52mm.stl": [74.0, 68.0, 26.0],
    "mill0_z_carrier_plate.stl": [72.0, 90.0, 14.0],
    "mill0_gantry_side_plate.stl": [110.0, 130.0, 14.0],
    "mill0_spoilboard_clamp.stl": [56.0, 22.0, 16.0],
}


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
    adj: dict[tuple[int, int, int], set[tuple[int, int, int]]] = defaultdict(set)

    def q(v: tuple[float, float, float]) -> tuple[int, int, int]:
        return (int(round(v[0] * 1000)), int(round(v[1] * 1000)), int(round(v[2] * 1000)))

    offset = 84
    for _ in range(tri_count):
        nx, ny, nz, x0, y0, z0, x1, y1, z1, x2, y2, z2, attr = struct.unpack_from("<12fH", raw, offset)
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
        adj[qa].update((qb, qc))
        adj[qb].update((qa, qc))
        adj[qc].update((qa, qb))

    bad_edges = sum(
        1 for (u, v), cnt in directed_edges.items() if cnt != 1 or directed_edges.get((v, u), 0) != 1
    )
    visited: set[tuple[int, int, int]] = set()
    connected_shells = 0
    for node in adj:
        if node not in visited:
            connected_shells += 1
            queue = deque([node])
            visited.add(node)
            while queue:
                curr = queue.popleft()
                for nxt in adj[curr]:
                    if nxt not in visited:
                        visited.add(nxt)
                        queue.append(nxt)

    volume_cm3 = (signed_vol_6 / 6.0) / 1000.0
    bounds_mm = [
        round(max_x - min_x, 3),
        round(max_y - min_y, 3),
        round(max_z - min_z, 3),
    ]
    assert degenerate == 0, f"{path.name}: found {degenerate} degenerate triangles"
    assert bad_edges == 0, f"{path.name}: found {bad_edges} non-manifold directed edges"
    assert connected_shells == 1, f"{path.name}: expected 1 connected solid shell, found {connected_shells}"
    assert volume_cm3 > 0.0, f"{path.name}: non-positive volume {volume_cm3}"

    return {
        "filename": path.name,
        "bytes": len(raw),
        "sha256": hashlib.sha256(raw).hexdigest(),
        "triangle_count": tri_count,
        "bounds_mm": bounds_mm,
        "volume_cm3": round(volume_cm3, 3),
        "watertight": True,
        "non_manifold_directed_edges": bad_edges,
        "connected_shells": connected_shells,
    }


def verify_spec(spec: dict[str, Any]) -> dict[str, Any]:
    """Audit mill0_spec.json safety envelope, Node-0 fit, benchmark citations, parts, and BOM."""
    assert spec["machine_id"] == "RWC-MILL-0"
    assert spec["work_envelope_mm"] == [180, 150, 65]
    ex, ey, ez = (float(v) for v in spec["work_envelope_mm"])

    # Strict <= 48V DC electrical safety envelope (zero mains AC spindle)
    assert spec["power_supply_v"] == 24 and 0 < float(spec["power_supply_v"]) <= 48.0
    assert spec["spindle_max_voltage_v"] == 48 and 0 < float(spec["spindle_max_voltage_v"]) <= 48.0
    spindle = spec["spindle"]
    assert 300 <= int(spindle["power_rating_w"]) <= 500
    assert abs(float(spindle["diameter_mm"]) - 52.0) < 1e-6
    assert spindle["mains_ac_spindle_forbidden"] is True

    # Firmware & structure
    assert spec["firmware"] == "grblHAL"
    fw = spec["firmware_details"]
    assert set(["RP2040", "STM32", "ESP32"]).issubset(set(fw["supported_mcus"]))
    assert fw["proprietary_software_required"] is False
    assert fw["z_probe_gcode"] == "G38.2"

    struct_cfg = spec["structure"]
    assert set(["2040", "2020"]).issubset(set(struct_cfg["extrusions"]))
    assert struct_cfg["linear_rails"]["model"] == "MGN12H"
    assert struct_cfg["leadscrews"]["anti_backlash"] is True
    assert struct_cfg["steppers"]["size"] == "NEMA-17" and int(struct_cfg["steppers"]["quantity"]) == 3
    assert struct_cfg["z_probe"]["gcode"] == "G38.2"
    assert struct_cfg["estop"]["hardware_mushroom_switch"] is True

    # Clean-room open-source attributions
    refs = {r["name"] for r in spec.get("reference_projects") or []}
    required_refs = {"Milo v1.5", "PrintNC Mini", "MPCNC", "grblHAL"}
    assert required_refs.issubset(refs), f"Missing reference_projects: {required_refs - refs}"

    # Safety limits
    safety = spec["safety_limits"]
    assert int(safety["max_spindle_rpm"]) == 12000
    assert float(safety["max_feed_mm_min"]) == 1500.0
    assert safety["require_enclosure_interlock"] is True
    assert float(safety["max_voltage_v"]) == 48.0
    assert safety["mains_ac_spindle_allowed"] is False

    # Verify Node-0 envelope fit against live node0_spec.json when present
    node0_spec_path = REPO_ROOT / "hardware" / "node-0" / "node0_spec.json"
    if node0_spec_path.is_file():
        node0 = json.loads(node0_spec_path.read_text(encoding="utf-8"))
        pcb_w = float(node0["controller_pcb"]["width_mm"])
        pcb_h = float(node0["controller_pcb"]["height_mm"])
        enc_dims = [float(v) for v in node0["enclosure"]["dimensions_mm"]]
    else:
        pcb_w, pcb_h = 54.0, 38.0
        enc_dims = [64.0, 46.0, 28.0]

    assert [pcb_w, pcb_h] == [54.0, 38.0]
    assert enc_dims == [64.0, 46.0, 28.0]
    fit = spec["node0_envelope_fit"]
    min_xy_margin = float(fit["min_clamping_margin_xy_per_side_mm"])
    min_z_clearance = float(fit["min_z_tooling_clearance_mm"])
    assert (ex - pcb_w) >= 2.0 * min_xy_margin and (ey - pcb_h) >= 2.0 * min_xy_margin
    assert (ex - enc_dims[0]) >= 2.0 * min_xy_margin
    assert (ey - enc_dims[1]) >= 2.0 * min_xy_margin
    assert (ez - enc_dims[2]) >= min_z_clearance

    # 4 structural parts check
    parts = spec["printable_or_machinable_parts"]
    assert len(parts) == 4
    got_parts = {p["filename"]: [float(v) for v in p["dimensions_mm"]] for p in parts}
    assert got_parts == EXPECTED_PARTS, f"Part catalog mismatch: {got_parts}"

    # Itemized commodity BOM math ($295-$340) and <=48V voltage gate
    bom = spec["bom"]
    assert len(bom) >= 10
    computed_total = 0.0
    for item in bom:
        assert item["open_commodity"] is True, item
        assert item["mains_ac_spindle"] is False, item
        assert 0.0 <= float(item["voltage_v"]) <= 48.0, item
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
    assert 295.0 <= declared_total <= 340.0, f"BOM total ${declared_total} outside $295-$340 target"

    return {
        "machine_id": spec["machine_id"],
        "work_envelope_mm": spec["work_envelope_mm"],
        "power_supply_v": spec["power_supply_v"],
        "spindle_max_voltage_v": spec["spindle_max_voltage_v"],
        "firmware": spec["firmware"],
        "node0_pcb_fit_margin_xy_mm": [round(ex - pcb_w, 2), round(ey - pcb_h, 2)],
        "node0_bracket_fit_margin_xyz_mm": [
            round(ex - enc_dims[0], 2),
            round(ey - enc_dims[1], 2),
            round(ez - enc_dims[2], 2),
        ],
        "bom_line_items": len(bom),
        "bom_total_usd": declared_total,
        "structural_part_count": len(parts),
    }


def verify_rwap_manifest(manifest: dict[str, Any], parsed_stls: dict[str, dict[str, Any]]) -> None:
    """Validate mill0_artifacts_manifest.json strictly against rwap.catalog.v1 contract."""
    assert manifest.get("ok") is True
    assert manifest.get("schema") == "rwap.catalog.v1"
    assert "artifact_id" not in manifest, "Catalog root must not define artifact_id"
    assert UTC_RE.match(str(manifest.get("generated_at", ""))), manifest.get("generated_at")

    artifacts = manifest.get("artifacts")
    assert isinstance(artifacts, list) and len(artifacts) == 4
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
        assert int(art["non_manifold_directed_edges"]) == 0
        assert float(art["volume_cm3"]) > 0.0

        prov = art["provenance"]
        assert len(str(prov.get("source", ""))) >= 2
        assert len(str(prov.get("generator", ""))) >= 2
        assert prov.get("work_order_id") is None
        assert prov.get("metrology_evidence_sha256") is None

        disk = parsed_stls[art["filename"]]
        assert art["sha256"] == disk["sha256"], f"SHA-256 mismatch for {art['filename']}"
        assert art["bytes"] == disk["bytes"]
        assert art["triangle_count"] == disk["triangle_count"]
        expected_bounds = EXPECTED_PARTS[art["filename"]]
        for got, exp in zip(disk["bounds_mm"], expected_bounds, strict=True):
            assert abs(got - exp) < 1e-2, f"Bounds mismatch for {art['filename']}: {got} vs {exp}"


def parse_grblhal_settings(settings_path: pathlib.Path) -> dict[int, float]:
    """Parse `$id=value` pairs from a grblHAL settings file."""
    parsed: dict[int, float] = {}
    for raw_line in settings_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        match = SETTING_LINE_RE.match(line)
        assert match is not None, f"Malformed grblHAL setting line: {line!r}"
        key = int(match.group(1))
        val = float(match.group(2))
        assert key not in parsed, f"Duplicate grblHAL setting ${key}"
        parsed[key] = val
    return parsed


def verify_grblhal_and_profiles(cfg_dir: pathlib.Path, spec: dict[str, Any]) -> dict[str, Any]:
    """Audit generated grblhal_mill0.settings, PCB/6061 profiles, and fail-closed safety gates."""
    settings_path = cfg_dir / "grblhal_mill0.settings"
    pcb_path = cfg_dir / "pcb_isolation_profile.json"
    alu_path = cfg_dir / "alu_6061_profile.json"
    assert settings_path.is_file() and pcb_path.is_file() and alu_path.is_file()

    settings = parse_grblhal_settings(settings_path)
    assert int(settings[20]) == 1, "Expected soft limits $20=1"
    assert int(settings[21]) == 1, "Expected hard limits $21=1"
    assert int(settings[22]) == 1, "Expected homing cycle $22=1"
    assert int(settings[32]) == 0, "Expected laser mode disabled ($32=0)"
    assert 0 < settings[30] <= 12000.0, f"Spindle max RPM $30={settings[30]} exceeds 12000"
    assert settings[110] <= 1500.0 and settings[111] <= 1500.0 and settings[112] <= 500.0
    assert abs(settings[130] - 180.0) < 1e-6
    assert abs(settings[131] - 150.0) < 1e-6
    assert abs(settings[132] - 65.0) < 1e-6
    assert int(settings[6]) == 1, "Expected Z-probe pin active-low ($6=1)"
    ctrl_mask = int(settings[14])
    assert (ctrl_mask & 0b1001) == 0b1001, (
        f"Expected $14 E-STOP (bit0) + enclosure door (bit3) interlock bits set, got {ctrl_mask}"
    )

    pcb = json.loads(pcb_path.read_text(encoding="utf-8"))
    assert pcb["schema"] == "rwc.cnc_machining_profile.v1"
    assert pcb["safety_gates"]["enclosure_interlock_required"] is True
    assert pcb["safety_gates"]["dust_extraction_required"] is True
    assert pcb["safety_gates"]["spindle_max_voltage_v"] <= 48
    assert pcb["z_probe_auto_level"]["gcode"].startswith("G38.2")
    for op_name, op in pcb["operations"].items():
        assert 0 < int(op["spindle_rpm"]) <= 12000, f"PCB {op_name} RPM unsafe"
        assert 0 < float(op["feed_mm_min"]) <= 1500.0, f"PCB {op_name} feed unsafe"
        assert 0 < float(op["plunge_mm_min"]) <= 400.0, f"PCB {op_name} plunge unsafe"

    alu = json.loads(alu_path.read_text(encoding="utf-8"))
    assert alu["schema"] == "rwc.cnc_machining_profile.v1"
    assert alu["material"] == "Aluminum_6061_T6"
    assert alu["safety_gates"]["enclosure_interlock_required"] is True
    assert alu["safety_gates"]["spindle_max_voltage_v"] <= 48
    assert alu["z_probe_sequence"]["gcode"].startswith("G38.2")
    for op_name, op in alu["operations"].items():
        assert 0 < int(op["spindle_rpm"]) <= 12000, f"Alu {op_name} RPM unsafe"
        assert 0 < float(op["feed_mm_min"]) <= 1500.0, f"Alu {op_name} feed unsafe"
        assert 0 < float(op["plunge_mm_min"]) <= 400.0, f"Alu {op_name} plunge unsafe"
        assert 0.005 <= float(op["chipload_mm_tooth"]) <= 0.06, f"Alu {op_name} chipload unsafe"

    # Fail-closed negative tests
    negative_mutations = [
        ("spindle_over_48v", lambda s: s.__setitem__("spindle_max_voltage_v", 110)),
        ("logic_over_48v", lambda s: s.__setitem__("power_supply_v", 60)),
        ("rpm_over_12000", lambda s: s["safety_limits"].__setitem__("max_spindle_rpm", 24000)),
        ("feed_over_1500", lambda s: s["safety_limits"].__setitem__("max_feed_mm_min", 3000)),
        ("interlock_disabled", lambda s: s["safety_limits"].__setitem__("require_enclosure_interlock", False)),
        ("mains_ac_allowed", lambda s: s["safety_limits"].__setitem__("mains_ac_spindle_allowed", True)),
    ]
    for label, mutate in negative_mutations:
        bad = copy.deepcopy(spec)
        mutate(bad)
        try:
            mill0_cfg.validate_mill0_safety(bad)
        except ValueError:
            pass
        else:
            raise AssertionError(f"Expected fail-closed rejection for negative test {label!r}")

    return {
        "soft_limits": int(settings[20]),
        "hard_limits": int(settings[21]),
        "homing": int(settings[22]),
        "max_rpm": int(settings[30]),
        "travel_bounds_mm": [settings[130], settings[131], settings[132]],
        "control_interlock_mask_dollar14": ctrl_mask,
        "pcb_operations_verified": sorted(pcb["operations"].keys()),
        "alu_6061_operations_verified": sorted(alu["operations"].keys()),
        "fail_closed_negative_tests_passed": len(negative_mutations),
    }


def _execute_in_root(
    spec: dict[str, Any],
    spec_path: pathlib.Path,
    spec_summary: dict[str, Any],
    root: pathlib.Path,
) -> dict[str, Any]:
    cad_run1 = root / "cad_run1"
    cad_run2 = root / "cad_run2"
    manifest_1 = mill0_cad.compile_mill0_parts(cad_run1, spec_path=spec_path)
    manifest_2 = mill0_cad.compile_mill0_parts(cad_run2, spec_path=spec_path)

    parsed_run1: dict[str, dict[str, Any]] = {}
    for filename in EXPECTED_PARTS:
        p1 = cad_run1 / filename
        p2 = cad_run2 / filename
        assert p1.is_file() and p2.is_file()
        info_1 = parse_and_verify_binary_stl(p1)
        info_2 = parse_and_verify_binary_stl(p2)
        assert info_1["sha256"] == info_2["sha256"], f"Non-deterministic STL hash for {filename}"
        parsed_run1[filename] = info_1

    m1_hash = hashlib.sha256((cad_run1 / "mill0_artifacts_manifest.json").read_bytes()).hexdigest()
    m2_hash = hashlib.sha256((cad_run2 / "mill0_artifacts_manifest.json").read_bytes()).hexdigest()
    assert m1_hash == m2_hash, "Non-deterministic mill0_artifacts_manifest.json"
    verify_rwap_manifest(manifest_1, parsed_run1)
    assert manifest_1 == manifest_2

    cfg_run1 = root / "cfg_run1"
    cfg_run2 = root / "cfg_run2"
    cfg_rep_1 = mill0_cfg.generate_grblhal_configs(cfg_run1, spec_path=spec_path)
    cfg_rep_2 = mill0_cfg.generate_grblhal_configs(cfg_run2, spec_path=spec_path)
    for fname in ("grblhal_mill0.settings", "pcb_isolation_profile.json", "alu_6061_profile.json"):
        assert cfg_rep_1["files"][fname]["sha256"] == cfg_rep_2["files"][fname]["sha256"], (
            f"Non-deterministic config hash for {fname}"
        )
    grbl_audit = verify_grblhal_and_profiles(cfg_run1, spec)

    return {
        "ok": True,
        "spec": spec_summary,
        "cad": {
            "manifest_schema": manifest_1["schema"],
            "manifest_sha256": m1_hash,
            "sha256_deterministic_across_2_runs": True,
            "parts": parsed_run1,
        },
        "grblhal_and_profiles": {
            "sha256_deterministic_across_2_runs": True,
            "files": cfg_rep_1["files"],
            "audit": grbl_audit,
        },
    }


def run_mill0_pipeline(out_dir: pathlib.Path | None = None) -> dict[str, Any]:
    spec_path = HERE / "mill0_spec.json"
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    spec_summary = verify_spec(spec)

    if out_dir is not None:
        out_dir.mkdir(parents=True, exist_ok=True)
        return _execute_in_root(spec, spec_path, spec_summary, out_dir)
    with tempfile.TemporaryDirectory(prefix="rwc-mill0-") as td:
        return _execute_in_root(spec, spec_path, spec_summary, pathlib.Path(td))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Verify RWC Mill-0 spec, deterministic watertight CAD STLs, and grblHAL safety configs."
    )
    parser.add_argument(
        "--out-dir",
        type=pathlib.Path,
        default=None,
        help="Optional directory to persist compiled STLs, manifest, grblHAL settings, and profiles",
    )
    args = parser.parse_args(argv)
    report = run_mill0_pipeline(out_dir=args.out_dir)
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
