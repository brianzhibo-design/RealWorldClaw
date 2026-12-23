#!/usr/bin/env python3
"""Validate a RealWorldClaw module directory against v2.0-draft.3 and H-class rules.

Pure Python 3 standard library (zero third-party dependencies).
Checks `module.json` schema, electrical/mechanical/FDM constraints from
`docs/specs/rwc-module-standard-v2-draft.zh.md`, and binary 96-byte EEPROM
identity record packing compatible with `software/humanoid-a/rwc_h1a/ident.py`.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import struct
import sys
from pathlib import Path
from typing import Any

SCHEMA_ID = "rwc.module_manifest.v1"
EXPECTED_RWC_MANIFEST = "2.0"

LAYOUT_V2 = 0x20
LAYOUT_H = 0x21

CLASS_CODE: dict[str, int] = {
    "sense": 0x01,
    "function": 0x02,
    "bridge": 0x03,
    "cable": 0x04,
    "relay": 0x05,
    "passive_tool": 0x06,
}

V2_CLASSES = {"sense", "function", "bridge", "cable", "relay"}

AUX_MODE_CODE: dict[str, int] = {
    "NC": 0x00,
    "DIN": 0x01,
    "DOUT": 0x02,
    "IRQ": 0x03,
    "PWM_OUT": 0x04,
    "PULSE_IN": 0x05,
    "PULSE_OUT": 0x06,
    "ANALOG_IN": 0x07,
    "UART": 0x08,
    "DIFF": 0x09,
}

AUX_LINK_CODE: dict[str, int] = {
    "none": 0,
    "uart": 1,
    "diff": 2,
}

ALLOWED_UNITS: set[str] = {
    "mm",
    "m",
    "deg",
    "rad",
    "mm/s",
    "deg/s",
    "N",
    "N·m",
    "mA",
    "A",
    "V",
    "W",
    "°C",
    "%",
    "Pa",
    "lx",
    "ms",
    "s",
    "Hz",
    "count",
}

ALLOWED_CALLERS = {"agent", "human"}
ALLOWED_LOCK_MEANS = {"m3", "snap", "h_latch"}
ALLOWED_ITEM_TYPES = {"number", "integer", "boolean", "enum", "string"}

SNAKE_ID_RE = re.compile(r"^[a-z][a-z0-9_]*$")
SEMVER_RE = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")
HW_VER_RE = re.compile(r"^(\d+)\.(\d+)$")
SIZE_U_RE = re.compile(r"^(?:[1-9]\d*U|H)$")

CANONICAL_V2_KEYS = (
    "rwc_manifest",
    "identity",
    "interface",
    "power",
    "mechanical",
    "limits",
    "properties",
    "actions",
    "events",
    "safe_state",
    "package_ref",
)


def crc16_ccitt_false(data: bytes) -> int:
    """CRC-16/CCITT-FALSE (poly 0x1021, init 0xFFFF), matching v2 §4.2 & ident.py."""
    crc = 0xFFFF
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            if crc & 0x8000:
                crc = ((crc << 1) ^ 0x1021) & 0xFFFF
            else:
                crc = (crc << 1) & 0xFFFF
    return crc


def canonical_manifest_bytes(data: dict[str, Any]) -> bytes:
    """Canonical UTF-8 JSON for manifest_digest (v2 §9.1 / build_manifests.py)."""
    subset = {k: data[k] for k in CANONICAL_V2_KEYS if k in data}
    for k, v in data.items():
        if k.startswith("x_"):
            subset[k] = v
    return json.dumps(subset, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode(
        "utf-8"
    )


def compute_manifest_digest(data: dict[str, Any]) -> bytes:
    return hashlib.sha256(canonical_manifest_bytes(data)).digest()[:8]


def _is_int(val: Any) -> bool:
    return isinstance(val, int) and not isinstance(val, bool)


def _is_num(val: Any) -> bool:
    return isinstance(val, (int, float)) and not isinstance(val, bool)


def pack_v2_identity_record(data: dict[str, Any], digest8: bytes) -> bytes:
    """Pack a 96-byte binary EEPROM identity record per v2 §4.2 and ident.py."""
    idn = data["identity"]
    itf = data["interface"]
    pw = data["power"]
    mech = data["mechanical"]
    eep = data["eeprom_id"]

    layout = int(eep["layout_ver"])
    cls_code = CLASS_CODE[idn["class"]]

    flags = 0
    if pw.get("external_input"):
        flags |= 0x01
    if mech.get("fixation") == "locked":
        flags |= 0x02
    if itf.get("type") == "smart":
        flags |= 0x04
    if pw.get("reports_current"):
        flags |= 0x08
    aux1_mode = (itf.get("aux1") or {}).get("mode", "NC")
    aux2_mode = (itf.get("aux2") or {}).get("mode", "NC")
    if aux1_mode == "IRQ" or aux2_mode == "IRQ":
        flags |= 0x10

    hw_match = HW_VER_RE.match(str(idn["hw_versions"][0]))
    hw_major = int(hw_match.group(1)) if hw_match else 0
    hw_minor = int(hw_match.group(2)) if hw_match else 1

    sv_match = SEMVER_RE.match(str(idn["manifest_version"]))
    maj = int(sv_match.group(1)) if sv_match else 0
    mnr = int(sv_match.group(2)) if sv_match else 1
    pat = int(sv_match.group(3)) if sv_match else 0

    if layout == LAYOUT_V2:
        vbus_max = int(pw["vbus_max_ma"])
        vbus_peak = int(pw["vbus_peak_ma"])
    else:
        vbus_max = int(pw.get("v5_max_ma", pw.get("vbus_max_ma", 0)))
        vbus_peak = int(pw.get("v5_peak_ma", pw.get("vbus_peak_ma", 0)))

    cap_uf = min(255, int(round(float(pw["input_cap_uf"]))))
    boot_ms = int(itf.get("boot_ms", 100))
    boot_10 = 0 if boot_ms == 100 else max(1, min(255, boot_ms // 10))
    i2c_addr = int(itf.get("i2c_address", 0))
    i2c_spd = 1 if int(itf.get("i2c_speed_khz", 100)) >= 400 else 0

    a1_code = AUX_MODE_CODE.get(aux1_mode, 0)
    a1_param = int((itf.get("aux1") or {}).get("param", 0)) & 0xFF
    a2_code = AUX_MODE_CODE.get(aux2_mode, 0)
    a2_param = int((itf.get("aux2") or {}).get("param", 0)) & 0xFF
    alink = AUX_LINK_CODE.get(str(itf.get("aux_link", "none")), 0)
    alink_param = int(itf.get("aux_link_param", 0)) & 0xFF

    model_bytes = str(idn["model"]).encode("ascii")[:16].ljust(16, b"\x00")

    rec = bytearray(96)
    struct.pack_into(
        "<2sBBBBHHBBI",
        rec,
        0x00,
        b"RW",
        layout,
        96,
        cls_code,
        flags,
        int(idn["vendor_id"]),
        int(idn["product_id"]),
        hw_major,
        hw_minor,
        1,
    )
    struct.pack_into(
        "<HHBBBB",
        rec,
        0x10,
        vbus_max,
        vbus_peak,
        cap_uf,
        boot_10,
        i2c_addr,
        i2c_spd,
    )
    struct.pack_into(
        "<BBBBBB",
        rec,
        0x18,
        a1_code,
        a1_param,
        a2_code,
        a2_param,
        alink,
        alink_param,
    )
    rec[0x20:0x30] = model_bytes
    rec[0x30:0x38] = digest8
    struct.pack_into("<BBHBB", rec, 0x38, maj, mnr, pat, 52, 26)
    struct.pack_into("<H", rec, 0x5E, crc16_ccitt_false(bytes(rec[:0x5E])))
    return bytes(rec)


def verify_packed_record(rec: bytes, expected_layout: int, expected_digest: bytes) -> list[str]:
    """Verify binary identity record per v2 §4.4 R-C12 and ident.py::parse_record."""
    errs: list[str] = []
    if len(rec) != 96:
        return [f"EEPROM record length {len(rec)} != 96"]
    magic, ver, length, cls_code, _flags, vid, _pid, _hw_m, _hw_n, _ser = struct.unpack_from(
        "<2sBBBBHHBBI", rec, 0x00
    )
    if magic != b"RW":
        errs.append(f"EEPROM magic {magic!r} != b'RW'")
    if ver != expected_layout or ver not in (LAYOUT_V2, LAYOUT_H):
        errs.append(f"EEPROM layout_ver 0x{ver:02X} != expected 0x{expected_layout:02X}")
    if length != 96:
        errs.append(f"EEPROM header length {length} != 96")
    (crc,) = struct.unpack_from("<H", rec, 0x5E)
    calc_crc = crc16_ccitt_false(rec[:0x5E])
    if crc != calc_crc:
        errs.append(f"EEPROM CRC16 mismatch: 0x{crc:04X} != 0x{calc_crc:04X}")
    if cls_code not in CLASS_CODE.values():
        errs.append(f"EEPROM class code 0x{cls_code:02X} invalid")
    if vid == 0:
        errs.append("EEPROM vendor_id 0x0000 invalid")
    v_max, v_peak, _cap, _boot, _i2c, _spd = struct.unpack_from("<HHBBBB", rec, 0x10)
    lim = (1200, 1500) if ver == LAYOUT_H else (700, 750)
    if v_max > lim[0] or v_peak > lim[1]:
        errs.append(f"EEPROM current ({v_max}, {v_peak}) exceeds limit {lim}")
    if rec[0x30:0x38] != expected_digest:
        errs.append("EEPROM manifest_digest bytes mismatch")
    return errs


def validate_module_dir(module_dir: Path, allow_template: bool = False) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []
    checks: dict[str, str] = {}

    if not module_dir.is_dir():
        return {
            "ok": False,
            "module_dir": str(module_dir),
            "errors": [f"Module directory not found: {module_dir}"],
            "warnings": [],
            "checks": {},
        }

    readme_path = module_dir / "README.md"
    if not readme_path.is_file() or readme_path.stat().st_size == 0:
        errors.append("Missing non-empty README.md in module directory")
    else:
        checks["readme_present"] = "PASS"

    manifest_path = module_dir / "module.json"
    if not manifest_path.is_file():
        errors.append("Missing module.json in module directory")
        return {
            "ok": False,
            "module_dir": str(module_dir),
            "errors": errors,
            "warnings": warnings,
            "checks": checks,
        }

    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        errors.append(f"Failed to parse module.json: {exc}")
        return {
            "ok": False,
            "module_dir": str(module_dir),
            "errors": errors,
            "warnings": warnings,
            "checks": checks,
        }

    if not isinstance(data, dict):
        errors.append("module.json top-level must be a JSON object")
        return {
            "ok": False,
            "module_dir": str(module_dir),
            "errors": errors,
            "warnings": warnings,
            "checks": checks,
        }

    # 1. Schema & template guard
    if data.get("schema") != SCHEMA_ID:
        errors.append(f"schema must be {SCHEMA_ID!r}, got {data.get('schema')!r}")
    if data.get("rwc_manifest") != EXPECTED_RWC_MANIFEST:
        errors.append(
            f"rwc_manifest must be {EXPECTED_RWC_MANIFEST!r}, got {data.get('rwc_manifest')!r}"
        )
    template_only = data.get("template_only", False)
    if not isinstance(template_only, bool):
        errors.append("template_only must be a boolean")
    elif template_only and not allow_template:
        errors.append(
            "template_only is true — replace template placeholders and set template_only=false "
            "(or pass --template only when validating hardware/modules/_template)"
        )
    checks["schema_and_template_guard"] = "PASS" if not errors else "FAIL"

    # 2. Honest design_status
    ds = data.get("design_status")
    if not isinstance(ds, dict):
        errors.append("Missing design_status object")
    else:
        lvl = ds.get("maturity_level")
        fab = ds.get("fabricated")
        tested = ds.get("bench_tested")
        cert = ds.get("safety_certified")
        if not _is_int(lvl) or not (0 <= lvl <= 4):
            errors.append("design_status.maturity_level must be an integer in 0..4")
        if not isinstance(fab, bool) or not isinstance(tested, bool) or not isinstance(cert, bool):
            errors.append(
                "design_status.fabricated, bench_tested, and safety_certified must be booleans"
            )
        elif _is_int(lvl):
            if lvl >= 4 and not (fab and tested):
                errors.append(
                    "maturity_level 4 requires fabricated=true and bench_tested=true"
                )
            if tested and not fab:
                errors.append("bench_tested=true is inconsistent with fabricated=false")
    checks["design_status"] = "PASS" if not any("design_status" in e or "maturity_level" in e or "bench_tested" in e for e in errors) else "FAIL"

    # 3. Identity
    idn = data.get("identity")
    cls_name = ""
    if not isinstance(idn, dict):
        errors.append("Missing identity object")
    else:
        vid = idn.get("vendor_id")
        pid = idn.get("product_id")
        if not _is_int(vid) or not (1 <= vid <= 0xFFFE):
            errors.append("identity.vendor_id must be an integer in 0x0001..0xFFFE")
        elif 0xFFF0 <= vid <= 0xFFFE:
            warnings.append(
                f"identity.vendor_id 0x{vid:04X} is in the DIY experimental range (0xFFF0-0xFFFE, not for commercial sale)"
            )
        if not _is_int(pid) or not (1 <= pid <= 0xFFFF):
            errors.append("identity.product_id must be an integer in 0x0001..0xFFFF")
        hw_vers = idn.get("hw_versions")
        if (
            not isinstance(hw_vers, list)
            or not hw_vers
            or not all(isinstance(v, str) and HW_VER_RE.match(v) for v in hw_vers)
        ):
            errors.append("identity.hw_versions must be a non-empty list of 'MAJOR.MINOR' strings")
        mver = idn.get("manifest_version")
        if not isinstance(mver, str) or not SEMVER_RE.match(mver):
            errors.append("identity.manifest_version must match 'MAJOR.MINOR.PATCH'")
        else:
            m_sv = SEMVER_RE.match(mver)
            assert m_sv is not None
            if int(m_sv.group(1)) > 255 or int(m_sv.group(2)) > 255 or int(m_sv.group(3)) > 65535:
                errors.append("identity.manifest_version numbers exceed EEPROM field width")
        model = idn.get("model")
        if not isinstance(model, str) or not model or len(model.encode("utf-8")) > 16:
            errors.append("identity.model must be a non-empty ASCII string of <= 16 bytes")
        else:
            try:
                model.encode("ascii")
            except UnicodeEncodeError:
                errors.append("identity.model must be pure ASCII")
            if not allow_template and "EXAMPLE" in model.upper():
                errors.append("identity.model still contains EXAMPLE placeholder")
        cls_name = str(idn.get("class", ""))
        if cls_name not in CLASS_CODE:
            errors.append(f"identity.class {cls_name!r} not in {sorted(CLASS_CODE)}")
        name = idn.get("name")
        if (
            not isinstance(name, dict)
            or not isinstance(name.get("zh"), str)
            or not name["zh"].strip()
            or not isinstance(name.get("en"), str)
            or not name["en"].strip()
        ):
            errors.append("identity.name must provide non-empty 'zh' and 'en' strings")

    # 4. Interface
    itf = data.get("interface")
    port_std = ""
    if not isinstance(itf, dict):
        errors.append("Missing interface object")
    else:
        port_std = str(itf.get("port_standard", ""))
        if port_std not in ("rwc-v2-8contact-magnetic", "rwc-h-class-15pin"):
            errors.append(
                "interface.port_standard must be 'rwc-v2-8contact-magnetic' or 'rwc-h-class-15pin'"
            )
        if port_std == "rwc-v2-8contact-magnetic" and cls_name and cls_name not in V2_CLASSES:
            errors.append(
                f"identity.class {cls_name!r} is not valid for v2 8-contact port (allowed: {sorted(V2_CLASSES)})"
            )
        itype = str(itf.get("type", ""))
        allowed_itypes = (
            {"direct", "smart"}
            if port_std == "rwc-v2-8contact-magnetic"
            else {"h_bus", "smart", "passive"}
        )
        if itype not in allowed_itypes:
            errors.append(f"interface.type {itype!r} not in {sorted(allowed_itypes)}")
        if port_std == "rwc-v2-8contact-magnetic":
            if cls_name == "function" and itype != "smart":
                errors.append("R-M12 violation: v2 function modules must use interface.type='smart'")
            if itype == "direct":
                drv = itf.get("driver")
                if not isinstance(drv, str) or not drv.strip():
                    errors.append("interface.type='direct' requires non-empty interface.driver")
        i2c_addr = itf.get("i2c_address", 0)
        if not _is_int(i2c_addr) or not (i2c_addr == 0 or 0x08 <= i2c_addr <= 0x77):
            errors.append("interface.i2c_address must be 0 (unused) or 7-bit 0x08..0x77")
        i2c_spd = itf.get("i2c_speed_khz", 100)
        if not _is_int(i2c_spd) or i2c_spd not in (100, 400):
            errors.append("interface.i2c_speed_khz must be 100 or 400")
        boot_ms = itf.get("boot_ms", 100)
        if not _is_int(boot_ms) or not (0 <= boot_ms <= 2550):
            errors.append("interface.boot_ms must be an integer in 0..2550 ms")
        if port_std == "rwc-v2-8contact-magnetic":
            for aux_key in ("aux1", "aux2"):
                aux_obj = itf.get(aux_key)
                if not isinstance(aux_obj, dict) or aux_obj.get("mode") not in AUX_MODE_CODE:
                    errors.append(
                        f"interface.{aux_key}.mode must be in {sorted(AUX_MODE_CODE)}"
                    )
            a1m = (itf.get("aux1") or {}).get("mode")
            a2m = (itf.get("aux2") or {}).get("mode")
            if a2m == "ANALOG_IN":
                errors.append("v2 §6.1/§6.3 violation: ANALOG_IN is allowed on aux1 only, never aux2")
            alink = str(itf.get("aux_link", "none"))
            if alink not in AUX_LINK_CODE:
                errors.append(f"interface.aux_link must be in {sorted(AUX_LINK_CODE)}")
            if alink == "uart" and (a1m != "UART" or a2m != "UART"):
                errors.append("interface.aux_link='uart' requires aux1.mode='UART' and aux2.mode='UART'")
            if alink == "diff" and (a1m != "DIFF" or a2m != "DIFF"):
                errors.append("interface.aux_link='diff' requires aux1.mode='DIFF' and aux2.mode='DIFF'")

    # 5. Power constraints (v2 §3.2, §3.4, §3.5, §7 / ident.py)
    pw = data.get("power")
    if not isinstance(pw, dict):
        errors.append("Missing power object")
    else:
        if port_std == "rwc-v2-8contact-magnetic":
            vr = pw.get("vbus_voltage_v")
            if (
                not isinstance(vr, list)
                or len(vr) != 2
                or not _is_num(vr[0])
                or not _is_num(vr[1])
                or vr[0] > 4.3
                or vr[1] < 5.5
            ):
                errors.append(
                    "R-M4 violation: power.vbus_voltage_v must cover [4.3, 5.5] V (min <= 4.3, max >= 5.5)"
                )
            vmax = pw.get("vbus_max_ma")
            vpeak = pw.get("vbus_peak_ma")
            ext = pw.get("external_input")
            rep_cur = pw.get("reports_current")
            if not _is_int(vmax) or not (0 <= vmax <= 700):
                errors.append("R-C21 violation: power.vbus_max_ma must be integer 0..700 mA")
            if not _is_int(vpeak) or not (0 <= vpeak <= 750):
                errors.append(
                    "R-C22 violation: power.vbus_peak_ma must be integer 0..750 mA (< 786 mA TPS2553 min limit)"
                )
            if _is_int(vmax) and _is_int(vpeak) and vpeak < vmax:
                errors.append("power.vbus_peak_ma must be >= power.vbus_max_ma")
            if not isinstance(rep_cur, bool):
                errors.append("power.reports_current must be a boolean")
            if ext is not None:
                if not isinstance(ext, dict):
                    errors.append("power.external_input must be null or an object")
                else:
                    if _is_int(vmax) and vmax > 200:
                        errors.append(
                            "R-M16 violation: modules with external_input must keep vbus_max_ma <= 200 mA"
                        )
                    if rep_cur is not True:
                        errors.append(
                            "R-M16 violation: modules with external_input must set reports_current=true"
                        )
            pre_cap = pw.get("pre_blocker_cap_uf")
            if not _is_num(pre_cap) or not (0.0 <= float(pre_cap) <= 1.0):
                errors.append(
                    "v2 §3.2 violation: power.pre_blocker_cap_uf must be <= 1.0 uF (for <= 10 ms VBUS discharge)"
                )
        elif port_std == "rwc-h-class-15pin":
            v5max = pw.get("v5_max_ma", pw.get("vbus_max_ma"))
            v5peak = pw.get("v5_peak_ma", pw.get("vbus_peak_ma"))
            if not _is_int(v5max) or not (0 <= v5max <= 1200):
                errors.append("H-class 5 V max current must be 0..1200 mA (ident.py)")
            if not _is_int(v5peak) or not (0 <= v5peak <= 1500):
                errors.append("H-class 5 V peak current must be 0..1500 mA (ident.py)")

        in_cap = pw.get("input_cap_uf")
        if not _is_num(in_cap) or not (0 <= float(in_cap) <= 255):
            errors.append("power.input_cap_uf must be in 0..255 uF (1-byte EEPROM field)")
        elif float(in_cap) > 47.0 and pw.get("soft_start") is not True:
            errors.append("R-M5 violation: power.input_cap_uf > 47 uF requires power.soft_start=true")

    # 6. Mechanical & FDM constraints (v2 §2.8, §9.2, 07-fdm-printing.md)
    mech = data.get("mechanical")
    if not isinstance(mech, dict):
        errors.append("Missing mechanical object")
    else:
        size = mech.get("size")
        if not isinstance(size, str) or not SIZE_U_RE.match(size):
            errors.append("mechanical.size must match '<n>U' (e.g. '1U', '2U') or 'H'")
        dims = mech.get("dimensions_mm")
        if (
            not isinstance(dims, list)
            or len(dims) != 3
            or not all(_is_num(d) and float(d) > 0 for d in dims)
        ):
            errors.append("mechanical.dimensions_mm must be [x, y, z] positive numbers in mm")
        elif any(float(d) > 220.0 for d in dims):
            warnings.append(
                f"mechanical.dimensions_mm {dims} exceeds standard 220x220x220 mm desktop FDM build volume"
            )
        mass_g = mech.get("mass_g")
        if not _is_num(mass_g) or float(mass_g) <= 0:
            errors.append("mechanical.mass_g must be a positive number")
        fix = mech.get("fixation")
        lmeans = mech.get("lock_means")
        if fix not in ("magnet", "locked"):
            errors.append("mechanical.fixation must be 'magnet' or 'locked'")
        if not isinstance(lmeans, list) or not all(x in ALLOWED_LOCK_MEANS for x in lmeans):
            errors.append(f"mechanical.lock_means must be a subset of {sorted(ALLOWED_LOCK_MEANS)}")
        elif fix == "locked" and not lmeans:
            errors.append("mechanical.fixation='locked' requires non-empty mechanical.lock_means")
        nozzle = mech.get("fdm_nozzle_mm", 0.4)
        if not _is_num(nozzle) or not (0.3 <= float(nozzle) <= 0.6):
            errors.append("mechanical.fdm_nozzle_mm must be in 0.3..0.6 mm (0.4 mm standard)")
        sup = mech.get("fdm_supports_g", 0.0)
        if not _is_num(sup) or float(sup) < 0.0:
            errors.append("mechanical.fdm_supports_g must be >= 0.0 g")
        elif float(sup) > 0.0:
            warnings.append(
                f"mechanical.fdm_supports_g is {sup} g (zero-support 0.00 g design strongly preferred)"
            )
        if port_std == "rwc-v2-8contact-magnetic":
            recess = mech.get("housing_recess_mm")
            if not _is_num(recess) or float(recess) < 0.1:
                errors.append(
                    "R-X20 violation: mechanical.housing_recess_mm must be >= 0.1 mm on B-side"
                )

    # 7. EEPROM ID chip constraints (v2 §4.1–4.2, Appendix B, ident.py)
    eep = data.get("eeprom_id")
    if not isinstance(eep, dict):
        errors.append("Missing eeprom_id object")
    else:
        ic = str(eep.get("candidate_ic", ""))
        if not ic.strip():
            errors.append("eeprom_id.candidate_ic must be non-empty")
        elif "DS28E05" in ic.upper():
            errors.append(
                "v2 Appendix B violation: DS28E05 is excluded (overdrive-only and 112 B < 128 B)"
            )
        esize = eep.get("eeprom_size_bytes")
        rsize = eep.get("record_size_bytes")
        csize = eep.get("user_calib_bytes")
        if not _is_int(esize) or esize < 128:
            errors.append("R-M10 violation: eeprom_id.eeprom_size_bytes must be >= 128 bytes")
        if rsize != 96:
            errors.append("v2 §4.2 violation: eeprom_id.record_size_bytes must be 96")
        if _is_int(esize) and (not _is_int(csize) or csize != esize - 96 or csize < 32):
            errors.append(
                "eeprom_id.user_calib_bytes must equal eeprom_size_bytes - 96 (>= 32 bytes)"
            )
        expected_layout = LAYOUT_V2 if port_std == "rwc-v2-8contact-magnetic" else LAYOUT_H
        if eep.get("layout_ver") != expected_layout:
            errors.append(
                f"eeprom_id.layout_ver must be {expected_layout} (0x{expected_layout:02X}) for {port_std}"
            )
        if eep.get("magic") != "RW":
            errors.append("eeprom_id.magic must be 'RW'")
        if eep.get("crc_algorithm") != "CRC-16/CCITT-FALSE":
            errors.append("eeprom_id.crc_algorithm must be 'CRC-16/CCITT-FALSE'")
        if eep.get("onewire_speed") != "standard_15.4kbps":
            errors.append(
                "R-M10 violation: eeprom_id.onewire_speed must be 'standard_15.4kbps'"
            )
        if eep.get("write_protected") is not True:
            errors.append("R-M11 violation: eeprom_id.write_protected must be true")

    # 8. Limits, properties, actions, events, safe_state (v2 §9.2 & manifest.py)
    limits = data.get("limits", [])
    props = data.get("properties", [])
    acts = data.get("actions", [])
    evs = data.get("events", [])
    if not all(isinstance(x, list) for x in (limits, props, acts, evs)):
        errors.append("limits, properties, actions, and events must be JSON arrays")
    else:
        limit_ids: set[str] = set()
        for lm in limits:
            if not isinstance(lm, dict) or not isinstance(lm.get("id"), str) or not SNAKE_ID_RE.match(lm["id"]):
                errors.append(f"Invalid limit id: {lm!r}")
                continue
            if lm["id"] in limit_ids:
                errors.append(f"Duplicate limit id: {lm['id']}")
            limit_ids.add(lm["id"])
            if "min" not in lm and "max" not in lm:
                errors.append(f"Limit {lm['id']} must specify at least min or max")

        prop_ids: set[str] = set()
        for pr in props:
            if not isinstance(pr, dict) or not isinstance(pr.get("id"), str) or not SNAKE_ID_RE.match(pr["id"]):
                errors.append(f"Invalid property id: {pr!r}")
                continue
            if pr["id"] in prop_ids:
                errors.append(f"Duplicate property id: {pr['id']}")
            prop_ids.add(pr["id"])
            pt = pr.get("type")
            if pt not in ALLOWED_ITEM_TYPES:
                errors.append(f"Property {pr['id']} has invalid type {pt!r}")
            if pt in ("number", "integer"):
                unit = pr.get("unit")
                if not isinstance(unit, str) or not unit:
                    errors.append(f"Property {pr['id']} missing unit")
                elif unit not in ALLOWED_UNITS:
                    warnings.append(
                        f"Property {pr['id']} uses extension unit {unit!r} outside v2 §9.2 core table"
                    )
                rng = pr.get("range")
                if (
                    not isinstance(rng, list)
                    or len(rng) != 2
                    or not _is_num(rng[0])
                    or not _is_num(rng[1])
                    or float(rng[0]) > float(rng[1])
                ):
                    errors.append(f"Property {pr['id']} range must be [min, max] with min <= max")
            lim_ref = pr.get("limit")
            if lim_ref is not None:
                if lim_ref not in limit_ids:
                    errors.append(f"Property {pr['id']} references unknown limit {lim_ref!r}")
                if not _is_num(pr.get("monitor_hz")) or float(pr["monitor_hz"]) <= 0:
                    errors.append(f"Property {pr['id']} has limit but missing positive monitor_hz")
            callers = pr.get("callers")
            if not isinstance(callers, list) or not callers or not set(callers).issubset(ALLOWED_CALLERS):
                errors.append(f"Property {pr['id']} callers must be non-empty subset of {sorted(ALLOWED_CALLERS)}")

        act_ids: dict[str, dict[str, Any]] = {}
        for act in acts:
            if not isinstance(act, dict) or not isinstance(act.get("id"), str) or not SNAKE_ID_RE.match(act["id"]):
                errors.append(f"Invalid action id: {act!r}")
                continue
            if act["id"] in act_ids:
                errors.append(f"Duplicate action id: {act['id']}")
            act_ids[act["id"]] = act
            callers = act.get("callers")
            if not isinstance(callers, list) or not callers or not set(callers).issubset(ALLOWED_CALLERS):
                errors.append(f"Action {act['id']} callers must be non-empty subset of {sorted(ALLOWED_CALLERS)}")

        if isinstance(itf, dict) and itf.get("type") == "direct" and acts:
            errors.append("v2 §5.2 violation: interface.type='direct' modules must not define actions")

        if cls_name == "function":
            if "stop" not in act_ids:
                errors.append("R-M15 violation: function modules must define a 'stop' action")
            else:
                stop_act = act_ids["stop"]
                if set(stop_act.get("callers", [])) != ALLOWED_CALLERS:
                    errors.append("R-M15 violation: 'stop' action callers must include both 'agent' and 'human'")
                if stop_act.get("preconditions"):
                    errors.append("R-M15 violation: 'stop' action must have empty preconditions")
            if not isinstance(data.get("safe_state"), dict):
                errors.append("v2 §9.2 violation: function modules must define safe_state")

    # 9. Canonical manifest_digest & 96-byte EEPROM record round-trip
    digest_hex = ""
    record_hex = ""
    if not errors:
        digest8 = compute_manifest_digest(data)
        digest_hex = digest8.hex()
        rec = pack_v2_identity_record(data, digest8)
        record_hex = rec.hex()
        expected_layout = LAYOUT_V2 if port_std == "rwc-v2-8contact-magnetic" else LAYOUT_H
        rec_errs = verify_packed_record(rec, expected_layout, digest8)
        errors.extend(rec_errs)
        checks["eeprom_96b_roundtrip"] = "PASS" if not rec_errs else "FAIL"
    else:
        checks["eeprom_96b_roundtrip"] = "SKIP"

    return {
        "ok": len(errors) == 0,
        "module_dir": str(module_dir),
        "model": (data.get("identity") or {}).get("model", ""),
        "port_standard": port_std,
        "template_only": bool(template_only) if isinstance(template_only, bool) else None,
        "manifest_digest_hex": digest_hex,
        "eeprom_record_bytes": 96 if record_hex else 0,
        "eeprom_record_hex": record_hex,
        "errors": errors,
        "warnings": warnings,
        "checks": checks,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Validate a RealWorldClaw v2 module directory and pack its 96-byte EEPROM identity record."
    )
    parser.add_argument(
        "module_dir",
        nargs="?",
        type=Path,
        default=None,
        help="Path to module directory containing module.json and README.md",
    )
    parser.add_argument(
        "--template",
        action="store_true",
        help="Validate hardware/modules/_template/ itself (allows template_only=true)",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit deterministic JSON validation output",
    )
    args = parser.parse_args(argv)

    default_dir = Path(__file__).resolve().parent
    target_dir = args.module_dir if args.module_dir is not None else default_dir
    if args.module_dir is None and not args.template:
        parser.error("Provide <module_dir> or pass --template to validate _template/")

    result = validate_module_dir(target_dir, allow_template=args.template)
    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        status = "PASS" if result["ok"] else "FAIL"
        print(
            f"verify_module [{status}]: {result['model'] or target_dir.name} "
            f"({result.get('port_standard', 'unknown')})"
        )
        if result.get("manifest_digest_hex"):
            print(
                f"  manifest_digest: {result['manifest_digest_hex']} "
                f"(96 B EEPROM record verified)"
            )
        for w in result["warnings"]:
            print(f"  WARN: {w}")
        for e in result["errors"]:
            print(f"  ERROR: {e}", file=sys.stderr)

    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
