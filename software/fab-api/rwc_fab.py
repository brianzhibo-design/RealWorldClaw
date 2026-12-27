#!/usr/bin/env python3
"""RealWorldClaw Unified Physical Execution & World-Factory API (v0.1).

Pure-stdlib implementation of `docs/RWC_EXECUTION_AND_HUMAN_DISPATCH_SPEC.md`:
  - Five standard execution modes:
      LOCAL_EDGE | DIRECT_API | ORDER_PACK | HUMAN_WO | CONSOLIDATION_HUB
  - Deterministic safety, legal, and cross-border hazmat/customs compliance gates
    enforced in code (voltage > 48V, restricted items, battery/magnet/RF routing).
  - Direct integration with `software/soul-runtime/rwc_soul.py` two-phase Decimal
    budget locking (`reserve` / `commit` / `release`) before paid dispatch.
  - Five concrete adapters:
      1) bambu_local       (LOCAL_EDGE — reads PRINTER_CALIBRATION.json)
      2) jlc_ecosystem     (ORDER_PACK + DFM rules -> DIRECT_API upgrade path)
      3) digikey_mouser    (DIRECT_API live HTTPS client + offline BOM checks)
      4) human_wo          (HUMAN_WO RWC-WO v1 + Challenge Nonce + Magic Link token)
      5) consolidation_hub (CONSOLIDATION_HUB China-to-Global kitting & A4 QC)
"""
from __future__ import annotations

import csv
import datetime as dt
import hashlib
import hmac
import io
import json
import math
import os
import pathlib
import re
import secrets
import sys
import urllib.error
import urllib.parse
import urllib.request
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Callable

sys.dont_write_bytecode = True

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
SOUL_RUNTIME_DIR = REPO_ROOT / "software" / "soul-runtime"
if str(SOUL_RUNTIME_DIR) not in sys.path:
    sys.path.insert(0, str(SOUL_RUNTIME_DIR))

import rwc_soul as soul  # noqa: E402

SCHEMA_VERSION = "0.1"
MONEY_QUANT = Decimal("0.01")

EXECUTION_MODES = (
    "LOCAL_EDGE",
    "DIRECT_API",
    "ORDER_PACK",
    "HUMAN_WO",
    "CONSOLIDATION_HUB",
)
EXECUTOR_TIERS = (
    "H0_owner",
    "H1_trusted",
    "H2_node_pool",
    "H3_factory_api",
    "R0_robot",
)
WO_STATES = (
    "DRAFT",
    "QUOTED",
    "RESERVED",
    "DISPATCHED",
    "CLAIMED",
    "IN_PROGRESS",
    "SUBMITTED",
    "VERIFIED",
    "SETTLED",
    "DISPUTED",
    "EXPIRED",
    "CANCELLED",
)

PROHIBITED_CATEGORIES = frozenset(
    {
        "weapon",
        "weapons",
        "firearm",
        "explosive",
        "hazardous_chemical",
        "pressurized_vessel",
        "restricted_export",
        "mains_ac_uncertified",
    }
)
PROHIBITED_TEXT_RE = re.compile(
    r"\b(?:firearm|silencer|suppressor|explosive|detonator|cyanide|chlorine\s+gas|"
    r"pressurized\s+cylinder|bypass\s+interlock)\b",
    re.IGNORECASE,
)
SAFE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{1,63}$")
LCSC_PART_RE = re.compile(r"^C\d{4,10}$")
HS_CODE_RE = re.compile(r"^\d{4,10}(?:\.\d{2})?$")


class FabError(Exception):
    """Structured error raised by RWC Fab API operations."""

    def __init__(self, code: str, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details or {}

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"ok": False, "code": self.code, "message": self.message}
        if self.details:
            out["details"] = self.details
        return out


def utc_now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0)


def utc_iso(ts: dt.datetime | None = None) -> str:
    val = ts or utc_now()
    return val.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_decimal_money(value: Any, *, field: str = "amount") -> Decimal:
    if isinstance(value, bool):
        raise FabError("INVALID_MONEY", f"{field} must be a non-negative decimal number")
    try:
        dec = Decimal(str(value).strip())
    except (InvalidOperation, ValueError) as exc:
        raise FabError("INVALID_MONEY", f"{field} is not a valid decimal: {value!r}") from exc
    if not dec.is_finite() or dec < Decimal("0"):
        raise FabError("INVALID_MONEY", f"{field} must be finite and >= 0")
    return dec.quantize(MONEY_QUANT, rounding=ROUND_HALF_UP)


def fmt_money(value: Decimal) -> str:
    return f"{value.quantize(MONEY_QUANT, rounding=ROUND_HALF_UP):.2f}"


def _validate_safe_id(value: str, *, field: str = "id") -> str:
    cleaned = str(value or "").strip()
    if not SAFE_ID_RE.match(cleaned) or ".." in cleaned:
        raise FabError("INVALID_ID", f"{field} must match [A-Za-z0-9][A-Za-z0-9._-]{{1,63}}")
    return cleaned


def _atomic_write_text(path: pathlib.Path, content: str, *, mode: int = 0o644) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + f".tmp.{os.getpid()}.{secrets.token_hex(4)}")
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(content)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except Exception:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def _atomic_write_json(path: pathlib.Path, payload: Any, *, mode: int = 0o644) -> None:
    _atomic_write_text(path, json.dumps(payload, indent=2, ensure_ascii=False) + "\n", mode=mode)


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _resolve_contained_root(runtime_dir: pathlib.Path | str | None) -> pathlib.Path | None:
    if runtime_dir is None or str(runtime_dir).strip() == "":
        env = os.environ.get("RWC_RUNTIME_DIR", "").strip()
        if not env:
            return None
        candidate = pathlib.Path(env).expanduser()
    else:
        candidate = pathlib.Path(runtime_dir).expanduser()
    if not candidate.exists():
        return None
    if candidate.is_symlink() or not candidate.is_dir():
        raise FabError("UNSAFE_RUNTIME_DIR", "runtime_dir must be a regular non-symlink directory")
    return candidate.resolve()


# ---------------------------------------------------------------------------
# 1) Deterministic Physical Safety, Legal & Customs Compliance Gate
# ---------------------------------------------------------------------------


def validate_safety_and_compliance(
    *,
    title: str = "",
    instructions: str = "",
    category: str = "general_hardware",
    voltage_v: float = 0.0,
    licensed_electrician_cert: bool = False,
    items: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Deterministic code-enforced safety, legal, and cross-border hazmat check."""
    violations: list[dict[str, str]] = []
    warnings: list[str] = []

    cat_norm = str(category or "general_hardware").strip().lower()
    if cat_norm in PROHIBITED_CATEGORIES:
        violations.append(
            {
                "code": "PROHIBITED_CATEGORY",
                "message": f"Category '{cat_norm}' is blocked by RWC deterministic gateway policy.",
            }
        )

    combined_text = f"{title}\n{instructions}"
    if PROHIBITED_TEXT_RE.search(combined_text):
        violations.append(
            {
                "code": "PROHIBITED_CONTENT",
                "message": "Request mentions prohibited physical hazard or restricted item.",
            }
        )

    try:
        v_num = float(voltage_v or 0.0)
    except (TypeError, ValueError) as exc:
        raise FabError("INVALID_VOLTAGE", "voltage_v must be numeric") from exc
    if not math.isfinite(v_num) or v_num < 0:
        raise FabError("INVALID_VOLTAGE", "voltage_v must be finite and >= 0")
    if v_num > 48.0 and not licensed_electrician_cert:
        violations.append(
            {
                "code": "HIGH_VOLTAGE_UNLICENSED",
                "message": (
                    f"Operating voltage {v_num:.1f}V exceeds 48V DC low-voltage envelope "
                    "without licensed_electrician_cert=true."
                ),
            }
        )

    has_battery = False
    has_magnet = False
    has_rf = False
    missing_hs_items: list[str] = []

    for idx, item in enumerate(items or []):
        if not isinstance(item, dict):
            continue
        item_name = str(item.get("name") or item.get("mpn") or f"item-{idx + 1}")
        item_cat = str(item.get("category") or "").strip().lower()
        if item_cat in PROHIBITED_CATEGORIES:
            violations.append(
                {
                    "code": "PROHIBITED_ITEM_CATEGORY",
                    "message": f"Item '{item_name}' has blocked category '{item_cat}'.",
                }
            )
        if item.get("has_battery") is True:
            has_battery = True
        if item.get("has_magnet") is True:
            has_magnet = True
        if item.get("has_rf") is True:
            has_rf = True
        hs = str(item.get("hs_code") or "").strip()
        if hs and not HS_CODE_RE.match(hs):
            violations.append(
                {
                    "code": "INVALID_HS_CODE",
                    "message": f"Item '{item_name}' has invalid hs_code '{hs}'.",
                }
            )
        elif not hs:
            missing_hs_items.append(item_name)

    if missing_hs_items:
        warnings.append(
            f"{len(missing_hs_items)} item(s) missing explicit hs_code; customs pre-declaration required before export."
        )

    hazmat_flags = {
        "has_battery": has_battery,
        "has_magnet": has_magnet,
        "has_rf": has_rf,
    }
    if has_battery and has_magnet:
        shipping_channel = "special_battery_and_magnet_split"
    elif has_battery:
        shipping_channel = "special_battery_air"
    elif has_magnet:
        shipping_channel = "special_magnet_air"
    elif has_rf:
        shipping_channel = "special_rf_compliance_air"
    else:
        shipping_channel = "general_air"

    return {
        "allowed": len(violations) == 0,
        "violations": violations,
        "warnings": warnings,
        "hazmat_flags": hazmat_flags,
        "recommended_shipping_channel": shipping_channel,
    }


# ---------------------------------------------------------------------------
# 2) Soul Two-Phase Budget Guard Integration
# ---------------------------------------------------------------------------


def evaluate_soul_budget_guard(
    runtime_dir: pathlib.Path | None,
    *,
    cost_usd: Decimal,
    action: str = "spend",
    reserve_tx: str | None = None,
    commit_tx: str | None = None,
    release_tx: str | None = None,
) -> dict[str, Any]:
    """Delegate financial safety exclusively to `rwc_soul.py` two-phase guards."""
    if cost_usd <= Decimal("0.00") and not (reserve_tx or commit_tx or release_tx):
        return {
            "allowed": True,
            "code": "ZERO_COST_READ_OR_PREP",
            "cost_usd": "0.00",
            "soul_checked": False,
        }
    if runtime_dir is None or not (runtime_dir / "WORLD_STATE.json").exists():
        return {
            "allowed": False,
            "code": "RUNTIME_UNINITIALIZED_FAIL_CLOSED",
            "cost_usd": fmt_money(cost_usd),
            "message": "Paid execution requires an initialized RWC runtime with bound budget limits.",
            "soul_checked": False,
        }
    res = soul.check_guard(
        runtime_dir,
        action=action,
        cost_usd=fmt_money(cost_usd),
        reserve_tx=reserve_tx,
        commit_tx=commit_tx,
        release_tx=release_tx,
    )
    res["soul_checked"] = True
    res["cost_usd"] = fmt_money(cost_usd)
    return res


# ---------------------------------------------------------------------------
# 3) Adapter 1: bambu_local (LOCAL_EDGE)
# ---------------------------------------------------------------------------


def _load_printer_calibration(runtime_dir: pathlib.Path | None, model: str, material: str) -> dict[str, Any] | None:
    if runtime_dir is None:
        return None
    cal_path = runtime_dir / "PRINTER_CALIBRATION.json"
    if not cal_path.exists() or cal_path.is_symlink():
        return None
    try:
        doc = json.loads(cal_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    profiles = doc.get("profiles") if isinstance(doc, dict) else None
    if not isinstance(profiles, dict):
        return None
    model_norm = re.sub(r"[^a-z0-9]+", "_", model.lower()).strip("_")
    mat_norm = re.sub(r"[^a-z0-9]+", "_", material.lower()).strip("_")
    for key, prof in profiles.items():
        key_norm = re.sub(r"[^a-z0-9]+", "_", str(key).lower()).strip("_")
        if isinstance(prof, dict) and model_norm in key_norm and mat_norm in key_norm:
            return {"profile_key": key, **prof}
    return None


def bambu_local_dfm_and_quote(req: dict[str, Any], runtime_dir: pathlib.Path | None = None) -> dict[str, Any]:
    dims = req.get("dimensions_mm") or [40.0, 40.0, 20.0]
    if not (isinstance(dims, list) and len(dims) == 3 and all(isinstance(x, (int, float)) and x > 0 for x in dims)):
        raise FabError("INVALID_DIMENSIONS", "dimensions_mm must be [x, y, z] positive numbers")
    x_mm, y_mm, z_mm = (float(dims[0]), float(dims[1]), float(dims[2]))
    qty = int(req.get("quantity", 1))
    if qty < 1 or qty > 500:
        raise FabError("INVALID_QUANTITY", "quantity must be between 1 and 500")
    material = str(req.get("material") or "PLA").strip().upper()
    printer_model = str(req.get("printer_model") or "Bambu Lab P2S").strip()
    nozzle_temp_c = float(req.get("nozzle_temp_c", 220.0 if material == "PLA" else 245.0))
    bed_temp_c = float(req.get("bed_temp_c", 55.0 if material == "PLA" else 75.0))
    mass_g = float(req.get("estimated_mass_g") or max(4.0, (x_mm * y_mm * z_mm) / 1000.0 * 0.28))

    issues: list[str] = []
    if x_mm > 256.0 or y_mm > 256.0 or z_mm > 256.0:
        issues.append(f"Part {x_mm:.1f}x{y_mm:.1f}x{z_mm:.1f}mm exceeds Bambu 256x256x256mm build volume.")
    if nozzle_temp_c > 260.0:
        issues.append(f"Nozzle temperature {nozzle_temp_c:.1f}C exceeds 260.0C safety ceiling.")
    if bed_temp_c > 100.0:
        issues.append(f"Bed temperature {bed_temp_c:.1f}C exceeds 100.0C safety ceiling.")

    filament_rate = Decimal("0.025") if material == "PLA" else Decimal("0.032")
    total_mass = Decimal(str(round(mass_g * qty, 2)))
    material_cost = (total_mass * filament_rate).quantize(MONEY_QUANT, rounding=ROUND_HALF_UP)
    est_minutes = max(12, int(round((mass_g * 2.4 + 8.0) * qty)))
    cal = _load_printer_calibration(runtime_dir, printer_model, material)

    return {
        "ok": True,
        "adapter": "bambu_local",
        "mode": "LOCAL_EDGE",
        "executor_tier": "R0_robot",
        "dfm_passed": len(issues) == 0,
        "dfm_issues": issues,
        "printer_model": printer_model,
        "material": material,
        "quantity": qty,
        "estimated_mass_g": float(total_mass),
        "estimated_print_minutes": est_minutes,
        "currency": "USD",
        "estimated_cost_usd": fmt_money(material_cost),
        "external_spend_usd": "0.00",
        "lead_time_hours": round(est_minutes / 60.0, 2),
        "calibration_applied": cal is not None,
        "calibration_profile": cal.get("profile_key") if cal else None,
        "actuation_note": "Execution routed through soul-guarded rwc_print MCP; printed != certified.",
    }


# ---------------------------------------------------------------------------
# 4) Adapter 2: jlc_ecosystem (ORDER_PACK + Deterministic DFM -> DIRECT_API)
# ---------------------------------------------------------------------------


def jlc_credentials_configured() -> bool:
    return bool(
        os.environ.get("JLC_APP_ID", "").strip()
        and os.environ.get("JLC_ACCESS_KEY", "").strip()
        and os.environ.get("JLC_SECRET_KEY", "").strip()
    )


def jlc_dfm_and_quote(req: dict[str, Any]) -> dict[str, Any]:
    """Deterministic DFM validation + transparent cost estimate for JLC 1-piece processes."""
    process = str(req.get("process") or "pcb_smt").strip().lower()
    qty = int(req.get("quantity", 5 if process == "pcb_smt" else 1))
    if qty < 1 or qty > 10000:
        raise FabError("INVALID_QUANTITY", "quantity must be between 1 and 10000")

    issues: list[str] = []
    warnings: list[str] = []
    portal_url = "https://cart.jlcpcb.com/"
    unit_price = Decimal("0.00")
    setup_fee = Decimal("0.00")
    lead_days = 3

    if process == "pcb_smt":
        layers = int(req.get("layers", 2))
        w_mm = float(req.get("width_mm", 50.0))
        h_mm = float(req.get("height_mm", 50.0))
        min_trace = float(req.get("min_trace_mm", 0.15))
        min_drill = float(req.get("min_drill_mm", 0.3))
        bom_items = req.get("bom") or []

        if layers not in (1, 2, 4, 6, 8):
            issues.append(f"Unsupported layer count {layers}; JLC standard supports 1/2/4/6/8 layers.")
        if w_mm <= 0 or h_mm <= 0 or w_mm > 400.0 or h_mm > 500.0:
            issues.append(f"Board size {w_mm}x{h_mm}mm outside JLC standard 400x500mm envelope.")
        trace_floor = 0.127 if layers <= 2 else 0.09
        if min_trace < trace_floor:
            issues.append(f"min_trace_mm {min_trace}mm below JLC {layers}L floor ({trace_floor}mm).")
        if min_drill < 0.2:
            issues.append(f"min_drill_mm {min_drill}mm below JLC 0.20mm mechanical drill floor.")

        missing_lcsc = []
        for idx, row in enumerate(bom_items):
            if not isinstance(row, dict):
                continue
            part = str(row.get("lcsc_part") or "").strip().upper()
            if not part or not LCSC_PART_RE.match(part):
                missing_lcsc.append(str(row.get("designator") or row.get("comment") or f"row-{idx + 1}"))
        if bom_items and missing_lcsc:
            issues.append(
                f"BOM rows missing valid LCSC Part # (Cxxxxx): {', '.join(missing_lcsc[:8])}"
            )

        area_cm2 = Decimal(str(round((w_mm * h_mm) / 100.0, 2)))
        if layers <= 2 and w_mm <= 100.0 and h_mm <= 100.0 and qty <= 5:
            pcb_cost = Decimal("2.00")
        else:
            layer_mult = Decimal("1.0") if layers <= 2 else Decimal("2.4") if layers == 4 else Decimal("4.2")
            pcb_cost = (Decimal("4.00") + area_cm2 * Decimal("0.04") * layer_mult * Decimal(str(max(1, qty / 5)))).quantize(
                MONEY_QUANT, rounding=ROUND_HALF_UP
            )
        smt_setup = Decimal("8.00") if bom_items else Decimal("0.00")
        ext_parts_fee = Decimal(str(len(bom_items))) * Decimal("1.50") if bom_items else Decimal("0.00")
        total = (pcb_cost + smt_setup + ext_parts_fee).quantize(MONEY_QUANT, rounding=ROUND_HALF_UP)
        setup_fee = smt_setup
        unit_price = (total / Decimal(str(qty))).quantize(MONEY_QUANT, rounding=ROUND_HALF_UP)
        lead_days = 4 if bom_items else 2
        portal_url = "https://cart.jlcpcb.com/quote"

    elif process in ("jlc3dp_sla", "jlc3dp_sls", "jlc3dp_mjf", "jlc3dp_metal"):
        dims = req.get("dimensions_mm") or [40.0, 40.0, 25.0]
        if not (isinstance(dims, list) and len(dims) == 3 and all(isinstance(x, (int, float)) and x > 0 for x in dims)):
            raise FabError("INVALID_DIMENSIONS", "dimensions_mm must be [x, y, z] positive numbers")
        x_mm, y_mm, z_mm = (float(dims[0]), float(dims[1]), float(dims[2]))
        min_wall = float(req.get("min_wall_mm", 1.2))
        wall_floor = 0.8 if process == "jlc3dp_sla" else 1.0
        if min_wall < wall_floor:
            issues.append(f"min_wall_mm {min_wall}mm below {process} floor ({wall_floor}mm).")
        if max(x_mm, y_mm, z_mm) > 300.0:
            warnings.append("Dimension > 300mm may require large-format printer surcharge on JLC3DP.")
        vol_cm3 = Decimal(str(round(float(req.get("volume_cm3") or (x_mm * y_mm * z_mm / 1000.0 * 0.35)), 2)))
        rate_map = {
            "jlc3dp_sla": Decimal("0.18"),
            "jlc3dp_sls": Decimal("0.42"),
            "jlc3dp_mjf": Decimal("0.48"),
            "jlc3dp_metal": Decimal("2.80"),
        }
        floor_map = {
            "jlc3dp_sla": Decimal("1.50"),
            "jlc3dp_sls": Decimal("4.50"),
            "jlc3dp_mjf": Decimal("5.50"),
            "jlc3dp_metal": Decimal("25.00"),
        }
        unit_price = max(floor_map[process], (vol_cm3 * rate_map[process]).quantize(MONEY_QUANT, rounding=ROUND_HALF_UP))
        total = (unit_price * Decimal(str(qty))).quantize(MONEY_QUANT, rounding=ROUND_HALF_UP)
        lead_days = 2 if process == "jlc3dp_sla" else 4
        portal_url = "https://jlc3dp.com/"

    elif process == "jlc_cnc":
        dims = req.get("dimensions_mm") or [50.0, 30.0, 12.0]
        if not (isinstance(dims, list) and len(dims) == 3 and all(isinstance(x, (int, float)) and x > 0 for x in dims)):
            raise FabError("INVALID_DIMENSIONS", "dimensions_mm must be [x, y, z] positive numbers")
        x_mm, y_mm, z_mm = (float(dims[0]), float(dims[1]), float(dims[2]))
        min_wall = float(req.get("min_wall_mm", 1.5))
        min_rad = float(req.get("min_internal_radius_mm", 1.0))
        material = str(req.get("material") or "6061-T6").strip().upper()
        if min_wall < 0.8:
            issues.append(f"min_wall_mm {min_wall}mm below JLC CNC 0.8mm floor.")
        if min_rad < 0.5:
            issues.append(f"min_internal_radius_mm {min_rad}mm below 0.5mm endmill floor.")
        vol_cm3 = Decimal(str(round((x_mm * y_mm * z_mm) / 1000.0, 2)))
        mat_mult = Decimal("1.0") if "6061" in material else Decimal("1.35") if "7075" in material else Decimal("1.6")
        setup_fee = Decimal("12.00")
        unit_price = max(Decimal("6.50"), (vol_cm3 * Decimal("0.22") * mat_mult).quantize(MONEY_QUANT, rounding=ROUND_HALF_UP))
        total = (setup_fee + unit_price * Decimal(str(qty))).quantize(MONEY_QUANT, rounding=ROUND_HALF_UP)
        lead_days = 5
        portal_url = "https://jlccnc.com/"
    else:
        raise FabError(
            "UNSUPPORTED_PROCESS",
            f"Unsupported JLC process '{process}'. Use pcb_smt, jlc3dp_sla, jlc3dp_sls, jlc3dp_mjf, jlc3dp_metal, or jlc_cnc.",
        )

    has_keys = jlc_credentials_configured()
    return {
        "ok": True,
        "adapter": "jlc_ecosystem",
        "mode": "DIRECT_API" if has_keys else "ORDER_PACK",
        "upgrade_target_mode": "DIRECT_API",
        "api_credentials_configured": has_keys,
        "executor_tier": "H3_factory_api",
        "process": process,
        "quantity": qty,
        "dfm_passed": len(issues) == 0,
        "dfm_issues": issues,
        "dfm_warnings": warnings,
        "currency": "USD",
        "setup_fee_usd": fmt_money(setup_fee),
        "unit_price_usd": fmt_money(unit_price),
        "estimated_total_usd": fmt_money(total),
        "estimated_lead_days": lead_days,
        "quote_basis": "transparent_formula_estimate_pre_api",
        "portal_url": portal_url,
    }


def create_jlc_order_pack(
    req: dict[str, Any],
    runtime_dir: pathlib.Path,
    *,
    order_id: str | None = None,
    emit_checkout_wo: bool = True,
) -> dict[str, Any]:
    """Generate a factory-ready JLC ORDER_PACK with CSV BOM/CPL, DFM report, and SHA-256 manifest."""
    root_real = _resolve_contained_root(runtime_dir)
    if root_real is None:
        raise FabError("MISSING_RUNTIME_DIR", "Valid runtime_dir is required to write ORDER_PACK artifacts.")

    safety = validate_safety_and_compliance(
        title=str(req.get("title") or "JLC Order Pack"),
        instructions=str(req.get("notes") or ""),
        category=str(req.get("category") or "general_hardware"),
        voltage_v=float(req.get("voltage_v", 0.0)),
        licensed_electrician_cert=bool(req.get("licensed_electrician_cert", False)),
        items=req.get("bom") if isinstance(req.get("bom"), list) else None,
    )
    if not safety["allowed"]:
        raise FabError("SAFETY_POLICY_BLOCKED", "Request blocked by safety/compliance gate.", safety)

    quote = jlc_dfm_and_quote(req)
    if not quote["dfm_passed"]:
        raise FabError("DFM_CHECK_FAILED", "ORDER_PACK generation aborted due to DFM violations.", quote)

    oid = _validate_safe_id(
        order_id or f"JLC-{utc_now().strftime('%Y%m%d')}-{secrets.token_hex(3).upper()}",
        field="order_id",
    )
    packs_root = root_real / "FAB_PACKS"
    packs_root.mkdir(parents=True, exist_ok=True)
    if packs_root.is_symlink():
        raise FabError("UNSAFE_PATH", "FAB_PACKS must not be a symlink")
    pack_dir = packs_root / oid
    pack_dir.mkdir(parents=True, exist_ok=True)

    artifacts: list[dict[str, Any]] = []

    def _record(filename: str, content: str) -> None:
        fpath = pack_dir / filename
        _atomic_write_text(fpath, content, mode=0o644)
        raw = content.encode("utf-8")
        artifacts.append(
            {
                "filename": filename,
                "relative_path": f"FAB_PACKS/{oid}/{filename}",
                "bytes": len(raw),
                "sha256": _sha256_bytes(raw),
            }
        )

    bom_rows = req.get("bom") or []
    if bom_rows:
        buf = io.StringIO()
        writer = csv.writer(buf, lineterminator="\n")
        writer.writerow(["Comment", "Designator", "Footprint", "LCSC Part #"])
        for row in bom_rows:
            writer.writerow(
                [
                    str(row.get("comment") or row.get("value") or ""),
                    str(row.get("designator") or ""),
                    str(row.get("footprint") or ""),
                    str(row.get("lcsc_part") or "").strip().upper(),
                ]
            )
        _record("bom_jlc.csv", buf.getvalue())

    cpl_rows = req.get("cpl") or []
    if cpl_rows:
        buf = io.StringIO()
        writer = csv.writer(buf, lineterminator="\n")
        writer.writerow(["Designator", "Mid X", "Mid Y", "Layer", "Rotation"])
        for row in cpl_rows:
            writer.writerow(
                [
                    str(row.get("designator") or ""),
                    f"{float(row.get('mid_x_mm', 0.0)):.3f}mm",
                    f"{float(row.get('mid_y_mm', 0.0)):.3f}mm",
                    str(row.get("layer") or "Top"),
                    f"{float(row.get('rotation_deg', 0.0)):.1f}",
                ]
            )
        _record("cpl_jlc.csv", buf.getvalue())

    _record("dfm_report.json", json.dumps({"quote": quote, "compliance": safety}, indent=2, ensure_ascii=False) + "\n")

    manifest = {
        "schema": "rwc.order_pack.v1",
        "order_id": oid,
        "adapter": "jlc_ecosystem",
        "mode": quote["mode"],
        "created_at": utc_iso(),
        "title": str(req.get("title") or oid),
        "process": quote["process"],
        "quantity": quote["quantity"],
        "estimated_total_usd": quote["estimated_total_usd"],
        "portal_url": quote["portal_url"],
        "compliance": safety,
        "artifacts": artifacts,
    }
    _atomic_write_json(pack_dir / "manifest.json", manifest, mode=0o644)

    linked_wo = None
    if emit_checkout_wo:
        linked_wo = dispatch_human_work_order(
            {
                "work_order_id": f"WO-{oid}",
                "title": f"1-Click JLC Checkout: {manifest['title']}",
                "executor_tier": "H0_owner",
                "instructions": (
                    f"Upload artifacts from FAB_PACKS/{oid}/ to {quote['portal_url']} "
                    f"(est. ${quote['estimated_total_usd']} USD), verify vendor quote matches estimate, "
                    "and submit order number + confirmation screenshot."
                ),
                "required_capabilities": ["account.jlc_checkout", "payment.owner_approval"],
                "required_evidence": ["vendor_order_confirmation_with_nonce"],
                "bounty": "0.00",
                "currency": "USD",
                "linked_order_pack": f"FAB_PACKS/{oid}/manifest.json",
            },
            root_real,
        )

    return {
        "ok": True,
        "order_id": oid,
        "pack_relative_dir": f"FAB_PACKS/{oid}",
        "manifest": manifest,
        "linked_work_order": linked_wo,
    }


# ---------------------------------------------------------------------------
# 5) Adapter 3: digikey_mouser (DIRECT_API with live HTTPS + offline BOM check)
# ---------------------------------------------------------------------------


def _default_http_json(
    url: str,
    *,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    body: dict[str, Any] | None = None,
    timeout_s: float = 10.0,
) -> dict[str, Any]:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req_headers = {"accept": "application/json", "user-agent": "RealWorldClaw-FabAPI/0.1"}
    if body is not None:
        req_headers["content-type"] = "application/json"
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, data=data, headers=req_headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:  # noqa: S310
            raw = resp.read().decode("utf-8", errors="replace")
            return json.loads(raw) if raw.strip() else {}
    except urllib.error.HTTPError as exc:
        raise FabError("UPSTREAM_HTTP_ERROR", f"Upstream API HTTP {exc.code}", {"status": exc.code}) from exc
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise FabError("UPSTREAM_NETWORK_ERROR", f"Upstream API unreachable: {exc}") from exc


def lookup_parts_digikey_mouser(
    parts: list[dict[str, Any]],
    *,
    provider: str = "auto",
    offline: bool = False,
    http_client: Callable[..., dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Query Mouser Search API v1 or DigiKey v4 when credentials are configured, or run offline BOM audit."""
    if not isinstance(parts, list) or not parts:
        raise FabError("INVALID_PARTS", "parts must be a non-empty list of {mpn, quantity, ...} objects")

    prov = str(provider or "auto").strip().lower()
    if prov not in ("auto", "mouser", "digikey"):
        raise FabError("INVALID_PROVIDER", "provider must be auto, mouser, or digikey")

    mouser_key = os.environ.get("MOUSER_API_KEY", "").strip()
    dk_id = os.environ.get("DIGIKEY_CLIENT_ID", "").strip()
    dk_secret = os.environ.get("DIGIKEY_CLIENT_SECRET", "").strip()
    dk_configured = bool(dk_id and dk_secret)
    mouser_configured = bool(mouser_key)

    chosen = prov
    if chosen == "auto":
        chosen = "mouser" if mouser_configured else ("digikey" if dk_configured else "mouser")

    compliance = validate_safety_and_compliance(title="BOM Parts Lookup", items=parts)
    if not compliance["allowed"]:
        raise FabError("SAFETY_POLICY_BLOCKED", "BOM contains restricted items.", compliance)

    if offline or (chosen == "mouser" and not mouser_configured) or (chosen == "digikey" and not dk_configured):
        normalized = []
        for idx, p in enumerate(parts):
            mpn = str(p.get("mpn") or "").strip()
            if not mpn:
                raise FabError("INVALID_MPN", f"BOM item #{idx + 1} is missing mpn")
            qty = int(p.get("quantity", 1))
            if qty < 1:
                raise FabError("INVALID_QUANTITY", f"Item {mpn} quantity must be >= 1")
            normalized.append(
                {
                    "mpn": mpn,
                    "quantity": qty,
                    "live_price_available": False,
                    "has_battery": bool(p.get("has_battery", False)),
                    "has_magnet": bool(p.get("has_magnet", False)),
                    "has_rf": bool(p.get("has_rf", False)),
                    "hs_code": str(p.get("hs_code") or "").strip() or None,
                }
            )
        return {
            "ok": True,
            "adapter": "digikey_mouser",
            "mode": "DIRECT_API",
            "provider": chosen,
            "live_queried": False,
            "credentials_configured": {"mouser": mouser_configured, "digikey": dk_configured},
            "setup_env_vars": ["MOUSER_API_KEY"] if chosen == "mouser" else ["DIGIKEY_CLIENT_ID", "DIGIKEY_CLIENT_SECRET"],
            "parts_validated": normalized,
            "compliance": compliance,
            "note": "Offline BOM validation only; configure free self-serve API keys for real-time pricing and stock.",
        }

    client = http_client or _default_http_json
    results: list[dict[str, Any]] = []
    total_usd = Decimal("0.00")

    if chosen == "mouser":
        base_url = os.environ.get("MOUSER_API_BASE", "https://api.mouser.com/api/v1").rstrip("/")
        for p in parts:
            mpn = str(p.get("mpn") or "").strip()
            qty = int(p.get("quantity", 1))
            url = f"{base_url}/search/partnumber?apiKey={urllib.parse.quote(mouser_key)}"
            resp = client(url, method="POST", body={"SearchByPartRequest": {"mouserPartNumber": mpn}})
            found = (((resp or {}).get("SearchResults") or {}).get("Parts") or [])
            top = found[0] if found else None
            unit_usd = None
            stock = 0
            if isinstance(top, dict):
                avail = str(top.get("AvailabilityInStock") or top.get("Availability") or "0")
                digits = re.findall(r"\d+", avail)
                stock = int(digits[0]) if digits else 0
                breaks = top.get("PriceBreaks") or []
                for brk in breaks:
                    if isinstance(brk, dict) and int(brk.get("Quantity", 1)) <= qty:
                        raw_p = re.sub(r"[^0-9.]", "", str(brk.get("Price") or ""))
                        if raw_p:
                            unit_usd = parse_decimal_money(raw_p, field="unit_price")
                if unit_usd is None and breaks and isinstance(breaks[0], dict):
                    raw_p = re.sub(r"[^0-9.]", "", str(breaks[0].get("Price") or ""))
                    if raw_p:
                        unit_usd = parse_decimal_money(raw_p, field="unit_price")
            line_total = (unit_usd * Decimal(str(qty))).quantize(MONEY_QUANT, rounding=ROUND_HALF_UP) if unit_usd is not None else None
            if line_total is not None:
                total_usd += line_total
            results.append(
                {
                    "mpn": mpn,
                    "quantity": qty,
                    "matched": top is not None,
                    "vendor_sku": top.get("MouserPartNumber") if isinstance(top, dict) else None,
                    "in_stock": stock,
                    "unit_price_usd": fmt_money(unit_usd) if unit_usd is not None else None,
                    "line_total_usd": fmt_money(line_total) if line_total is not None else None,
                }
            )
    else:
        base_url = os.environ.get("DIGIKEY_API_BASE", "https://api.digikey.com").rstrip("/")
        token_resp = client(
            f"{base_url}/v1/oauth2/token",
            method="POST",
            body={"client_id": dk_id, "client_secret": dk_secret, "grant_type": "client_credentials"},
        )
        access_token = str((token_resp or {}).get("access_token") or "").strip()
        if not access_token:
            raise FabError("DIGIKEY_AUTH_FAILED", "DigiKey OAuth2 token response missing access_token")
        headers = {"Authorization": f"Bearer {access_token}", "X-DIGIKEY-Client-Id": dk_id}
        for p in parts:
            mpn = str(p.get("mpn") or "").strip()
            qty = int(p.get("quantity", 1))
            resp = client(
                f"{base_url}/products/v4/search/{urllib.parse.quote(mpn)}/productdetails",
                method="GET",
                headers=headers,
            )
            prod = (resp or {}).get("Product") if isinstance(resp, dict) else None
            stock = int(prod.get("QuantityAvailable", 0)) if isinstance(prod, dict) else 0
            unit_raw = prod.get("UnitPrice") if isinstance(prod, dict) else None
            unit_usd = parse_decimal_money(unit_raw, field="unit_price") if unit_raw is not None else None
            line_total = (unit_usd * Decimal(str(qty))).quantize(MONEY_QUANT, rounding=ROUND_HALF_UP) if unit_usd is not None else None
            if line_total is not None:
                total_usd += line_total
            results.append(
                {
                    "mpn": mpn,
                    "quantity": qty,
                    "matched": isinstance(prod, dict),
                    "vendor_sku": prod.get("DigiKeyPartNumber") if isinstance(prod, dict) else None,
                    "in_stock": stock,
                    "unit_price_usd": fmt_money(unit_usd) if unit_usd is not None else None,
                    "line_total_usd": fmt_money(line_total) if line_total is not None else None,
                }
            )

    return {
        "ok": True,
        "adapter": "digikey_mouser",
        "mode": "DIRECT_API",
        "provider": chosen,
        "live_queried": True,
        "currency": "USD",
        "estimated_total_usd": fmt_money(total_usd),
        "results": results,
        "compliance": compliance,
    }


# ---------------------------------------------------------------------------
# 6) Adapter 4: human_wo (RWC-WO v1 + Challenge Nonce + Magic-Link Token Store)
# ---------------------------------------------------------------------------


def _token_store_path(root_real: pathlib.Path) -> pathlib.Path:
    wo_dir = root_real / "WORK_ORDERS"
    wo_dir.mkdir(parents=True, exist_ok=True)
    if wo_dir.is_symlink():
        raise FabError("UNSAFE_PATH", "WORK_ORDERS must not be a symlink")
    return wo_dir / ".wo_tokens.json"


def _load_token_store(root_real: pathlib.Path) -> dict[str, Any]:
    path = _token_store_path(root_real)
    if not path.exists():
        return {"schema": "rwc.wo_tokens.v1", "tokens": {}}
    if path.is_symlink():
        raise FabError("UNSAFE_PATH", ".wo_tokens.json must not be a symlink")
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(doc, dict) and isinstance(doc.get("tokens"), dict):
            return doc
    except (OSError, json.JSONDecodeError):
        pass
    return {"schema": "rwc.wo_tokens.v1", "tokens": {}}


def _save_token_store(root_real: pathlib.Path, store: dict[str, Any]) -> None:
    path = _token_store_path(root_real)
    _atomic_write_json(path, store, mode=0o600)


def issue_work_order_magic_link(
    runtime_dir: pathlib.Path,
    work_order_id: str,
    *,
    base_url: str | None = None,
    ttl_seconds: int = 86400,
) -> dict[str, Any]:
    """Issue a scoped single-use Magic-Link token + Challenge Nonce for an existing Work Order."""
    root_real = _resolve_contained_root(runtime_dir)
    if root_real is None:
        raise FabError("MISSING_RUNTIME_DIR", "Valid runtime_dir is required")
    wo_id = _validate_safe_id(work_order_id, field="work_order_id")
    wo_path = root_real / "WORK_ORDERS" / f"{wo_id}.json"
    if not wo_path.exists() or wo_path.is_symlink():
        raise FabError("WORK_ORDER_NOT_FOUND", f"Work order {wo_id}.json not found")

    wo_doc = json.loads(wo_path.read_text(encoding="utf-8"))
    challenge = wo_doc.get("verification_challenge")
    if not isinstance(challenge, dict) or not str(challenge.get("nonce") or "").strip():
        nonce = f"{wo_id}/{secrets.token_hex(3).upper()}"
        wo_doc["verification_challenge"] = {
            "nonce": nonce,
            "required_evidence": ["photo_with_handwritten_nonce"],
        }
        _atomic_write_json(wo_path, wo_doc, mode=0o644)
    else:
        nonce = str(challenge["nonce"]).strip()

    raw_token = secrets.token_urlsafe(24)
    token_hash = _sha256_bytes(raw_token.encode("utf-8"))
    now = utc_now()
    expires_at = utc_iso(now + dt.timedelta(seconds=max(300, min(int(ttl_seconds), 7 * 86400))))

    store = _load_token_store(root_real)
    store["tokens"][wo_id] = {
        "token_hash": token_hash,
        "nonce": nonce,
        "issued_at": utc_iso(now),
        "expires_at": expires_at,
        "used_at": None,
    }
    _save_token_store(root_real, store)

    host = (base_url or os.environ.get("RWC_HARNESS_PUBLIC_URL") or "http://127.0.0.1:8765").rstrip("/")
    magic_url = f"{host}/rwc/wo?id={urllib.parse.quote(wo_id)}&token={urllib.parse.quote(raw_token)}"
    return {
        "ok": True,
        "work_order_id": wo_id,
        "challenge_nonce": nonce,
        "expires_at": expires_at,
        "magic_token": raw_token,
        "magic_url": magic_url,
    }


def verify_work_order_magic_token(runtime_dir: pathlib.Path, work_order_id: str, token: str) -> dict[str, Any]:
    """Constant-time validation of a single-use Magic-Link token."""
    root_real = _resolve_contained_root(runtime_dir)
    if root_real is None:
        return {"valid": False, "code": "MISSING_RUNTIME_DIR"}
    try:
        wo_id = _validate_safe_id(work_order_id, field="work_order_id")
    except FabError:
        return {"valid": False, "code": "INVALID_WORK_ORDER_ID"}
    if not isinstance(token, str) or not token.strip():
        return {"valid": False, "code": "MISSING_TOKEN"}

    store = _load_token_store(root_real)
    rec = store.get("tokens", {}).get(wo_id)
    if not isinstance(rec, dict):
        return {"valid": False, "code": "TOKEN_NOT_FOUND"}
    if rec.get("used_at"):
        return {"valid": False, "code": "TOKEN_ALREADY_USED"}

    expected_hash = str(rec.get("token_hash") or "")
    provided_hash = _sha256_bytes(token.strip().encode("utf-8"))
    if not expected_hash or not hmac.compare_digest(expected_hash, provided_hash):
        return {"valid": False, "code": "TOKEN_MISMATCH"}

    exp_str = str(rec.get("expires_at") or "")
    try:
        exp_dt = dt.datetime.fromisoformat(exp_str.replace("Z", "+00:00"))
    except ValueError:
        return {"valid": False, "code": "TOKEN_CORRUPT"}
    if utc_now() > exp_dt:
        return {"valid": False, "code": "TOKEN_EXPIRED"}

    return {"valid": True, "work_order_id": wo_id, "nonce": rec.get("nonce"), "expires_at": exp_str}


def dispatch_human_work_order(req: dict[str, Any], runtime_dir: pathlib.Path) -> dict[str, Any]:
    """Create a forward-compatible RWC-WO v1 human work order with Soul budget guard and Magic Link."""
    root_real = _resolve_contained_root(runtime_dir)
    if root_real is None:
        raise FabError("MISSING_RUNTIME_DIR", "Valid runtime_dir is required to dispatch a human work order.")

    tier = str(req.get("executor_tier") or "H0_owner").strip()
    if tier not in EXECUTOR_TIERS:
        raise FabError("INVALID_TIER", f"executor_tier must be one of {EXECUTOR_TIERS}")

    title = str(req.get("title") or "").strip()
    instructions = str(req.get("instructions") or "").strip()
    if not title or not instructions:
        raise FabError("INVALID_WO", "title and instructions are required")

    safety = validate_safety_and_compliance(
        title=title,
        instructions=instructions,
        category=str(req.get("category") or "general_hardware"),
        voltage_v=float(req.get("voltage_v", 0.0)),
        licensed_electrician_cert=bool(req.get("licensed_electrician_cert", False)),
    )
    if not safety["allowed"]:
        raise FabError("SAFETY_POLICY_BLOCKED", "Human work order rejected by safety/legal gate.", safety)

    bounty = parse_decimal_money(req.get("bounty", "0.00"), field="bounty")
    currency = str(req.get("currency") or "USD").strip().upper()
    wo_id = _validate_safe_id(
        req.get("work_order_id") or f"WO-{utc_now().strftime('%Y%m%d')}-{secrets.token_hex(3).upper()}",
        field="work_order_id",
    )

    tx_id: str | None = None
    budget_receipt: dict[str, Any] = {"allowed": True, "code": "ZERO_BOUNTY", "cost_usd": "0.00"}
    if bounty > Decimal("0.00"):
        tx_id = f"tx-{wo_id.lower()}"
        budget_receipt = evaluate_soul_budget_guard(
            root_real,
            cost_usd=bounty,
            action="spend",
            reserve_tx=tx_id,
        )
        if not budget_receipt.get("allowed"):
            raise FabError(
                "BUDGET_GUARD_DENIED",
                f"Paid human work order ({fmt_money(bounty)} {currency}) denied by Soul budget lock.",
                budget_receipt,
            )

    claim_ttl_s = max(300, min(int(req.get("claim_ttl_s", 1800)), 86400))
    due_hours = max(1, min(int(req.get("due_hours", 48)), 720))
    now = utc_now()
    due_at = utc_iso(now + dt.timedelta(hours=due_hours))
    nonce = f"{wo_id}/{secrets.token_hex(3).upper()}"

    capabilities = [str(c).strip() for c in (req.get("required_capabilities") or ["camera.macro_photo"]) if str(c).strip()]
    req_evidence = [str(e).strip() for e in (req.get("required_evidence") or ["photo_with_handwritten_nonce"]) if str(e).strip()]

    wo_doc: dict[str, Any] = {
        "schema": "rwc.wo.v1",
        "id": wo_id.lower(),
        "work_order_id": wo_id,
        "title": title,
        "status": "in_progress",
        "lifecycle_state": "DISPATCHED",
        "print_stage": "AWAITING_HUMAN_EXECUTION",
        "verdict": "PENDING",
        "created_at": utc_iso(now),
        "dispatched_at": utc_iso(now),
        "instructions": instructions,
        "executor_tier": tier,
        "required_capabilities": capabilities,
        "verification_challenge": {
            "nonce": nonce,
            "required_evidence": req_evidence,
        },
        "settlement": {
            "tx_id": tx_id,
            "bounty": fmt_money(bounty),
            "currency": currency,
            "claim_ttl_s": claim_ttl_s,
            "claimed_by": None,
            "claimed_at": None,
            "due_at": due_at,
            "state": "RESERVED" if tx_id else "ZERO_BOUNTY",
        },
        "compliance": safety,
        "acceptance_evidence": None,
    }
    if req.get("linked_order_pack"):
        wo_doc["linked_order_pack"] = str(req["linked_order_pack"])
    if isinstance(req.get("pre_registered_acceptance_criteria"), dict):
        wo_doc["pre_registered_acceptance_criteria"] = req["pre_registered_acceptance_criteria"]

    wo_dir = root_real / "WORK_ORDERS"
    wo_dir.mkdir(parents=True, exist_ok=True)
    wo_path = wo_dir / f"{wo_id}.json"
    _atomic_write_json(wo_path, wo_doc, mode=0o644)

    magic = issue_work_order_magic_link(root_real, wo_id, base_url=req.get("base_url"))

    webhook_receipt: dict[str, Any] = {"sent": False, "reason": "webhook_not_configured"}
    webhook_url = str(req.get("webhook_url") or os.environ.get("RWC_WO_WEBHOOK_URL") or "").strip()
    if webhook_url and webhook_url.startswith(("http://", "https://")) and not req.get("skip_webhook"):
        try:
            _default_http_json(
                webhook_url,
                method="POST",
                body={
                    "event": "rwc.work_order.dispatched",
                    "work_order_id": wo_id,
                    "title": title,
                    "executor_tier": tier,
                    "challenge_nonce": nonce,
                    "bounty": fmt_money(bounty),
                    "currency": currency,
                    "due_at": due_at,
                    "magic_url": magic["magic_url"],
                },
                timeout_s=5.0,
            )
            webhook_receipt = {"sent": True}
        except FabError as exc:
            webhook_receipt = {"sent": False, "reason": exc.code}

    return {
        "ok": True,
        "adapter": "human_wo",
        "mode": "HUMAN_WO",
        "work_order_id": wo_id,
        "relative_path": f"WORK_ORDERS/{wo_id}.json",
        "executor_tier": tier,
        "challenge_nonce": nonce,
        "magic_url": magic["magic_url"],
        "expires_at": magic["expires_at"],
        "budget_guard": budget_receipt,
        "webhook": webhook_receipt,
    }


def claim_work_order(runtime_dir: pathlib.Path, work_order_id: str, worker_id: str) -> dict[str, Any]:
    """Claim a dispatched Work Order with TTL tracking."""
    root_real = _resolve_contained_root(runtime_dir)
    if root_real is None:
        raise FabError("MISSING_RUNTIME_DIR", "Valid runtime_dir is required")
    wo_id = _validate_safe_id(work_order_id, field="work_order_id")
    wid = _validate_safe_id(worker_id, field="worker_id")
    wo_path = root_real / "WORK_ORDERS" / f"{wo_id}.json"
    if not wo_path.exists() or wo_path.is_symlink():
        raise FabError("WORK_ORDER_NOT_FOUND", f"{wo_id}.json not found")
    wo_doc = json.loads(wo_path.read_text(encoding="utf-8"))
    settlement = wo_doc.setdefault("settlement", {})
    if wo_doc.get("lifecycle_state") not in ("DISPATCHED", "EXPIRED", None):
        raise FabError("INVALID_STATE_TRANSITION", f"Cannot claim work order in state {wo_doc.get('lifecycle_state')}")
    now = utc_now()
    settlement["claimed_by"] = wid
    settlement["claimed_at"] = utc_iso(now)
    wo_doc["lifecycle_state"] = "CLAIMED"
    _atomic_write_json(wo_path, wo_doc, mode=0o644)
    return {
        "ok": True,
        "work_order_id": wo_id,
        "lifecycle_state": "CLAIMED",
        "claimed_by": wid,
        "claimed_at": settlement["claimed_at"],
        "claim_ttl_s": settlement.get("claim_ttl_s", 1800),
    }


def inspect_work_order_lifecycle(
    runtime_dir: pathlib.Path,
    *,
    work_order_id: str | None = None,
    requeue_expired: bool = False,
    now_override: dt.datetime | None = None,
) -> dict[str, Any]:
    """Inspect Work Order states and optionally auto-requeue expired claims."""
    root_real = _resolve_contained_root(runtime_dir)
    if root_real is None:
        raise FabError("MISSING_RUNTIME_DIR", "Valid runtime_dir is required")
    wo_dir = root_real / "WORK_ORDERS"
    if not wo_dir.exists():
        return {"ok": True, "count": 0, "requeued": [], "items": []}

    now = now_override or utc_now()
    targets: list[pathlib.Path] = []
    if work_order_id:
        wo_id = _validate_safe_id(work_order_id, field="work_order_id")
        p = wo_dir / f"{wo_id}.json"
        if not p.exists() or p.is_symlink():
            raise FabError("WORK_ORDER_NOT_FOUND", f"{wo_id}.json not found")
        targets.append(p)
    else:
        targets = sorted(p for p in wo_dir.glob("*.json") if not p.name.startswith(".") and not p.is_symlink())

    items: list[dict[str, Any]] = []
    requeued: list[str] = []

    for p in targets:
        try:
            doc = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(doc, dict):
            continue
        wid = str(doc.get("work_order_id") or p.stem)
        state = str(doc.get("lifecycle_state") or doc.get("status") or "UNKNOWN")
        settlement = doc.get("settlement") if isinstance(doc.get("settlement"), dict) else {}
        claim_expired = False

        if state == "CLAIMED" and settlement.get("claimed_at"):
            try:
                claimed_dt = dt.datetime.fromisoformat(str(settlement["claimed_at"]).replace("Z", "+00:00"))
                ttl_s = int(settlement.get("claim_ttl_s", 1800))
                if (now - claimed_dt).total_seconds() > ttl_s:
                    claim_expired = True
            except ValueError:
                pass

        if claim_expired and requeue_expired:
            settlement["claimed_by"] = None
            settlement["claimed_at"] = None
            doc["lifecycle_state"] = "DISPATCHED"
            doc["requeue_count"] = int(doc.get("requeue_count", 0)) + 1
            _atomic_write_json(p, doc, mode=0o644)
            state = "DISPATCHED"
            requeued.append(wid)

        items.append(
            {
                "work_order_id": wid,
                "title": doc.get("title") or wid,
                "executor_tier": doc.get("executor_tier") or "H0_owner",
                "lifecycle_state": state,
                "verdict": doc.get("verdict") or "PENDING",
                "challenge_nonce": (doc.get("verification_challenge") or {}).get("nonce"),
                "claim_expired": claim_expired,
                "bounty": settlement.get("bounty", "0.00"),
                "currency": settlement.get("currency", "USD"),
            }
        )

    return {"ok": True, "count": len(items), "requeued": requeued, "items": items}


# ---------------------------------------------------------------------------
# 7) Adapter 5: consolidation_hub (China-to-Global Kitting & Pre-Export QC)
# ---------------------------------------------------------------------------


def plan_consolidation_hub(
    req: dict[str, Any],
    runtime_dir: pathlib.Path | None = None,
    *,
    emit_hub_qc_wo: bool = False,
) -> dict[str, Any]:
    """Plan a multi-supplier China-to-Global kitting shipment with hazmat splitting & A4 ArUco QC."""
    sub_orders = req.get("sub_orders")
    if not isinstance(sub_orders, list) or not sub_orders:
        raise FabError("INVALID_SUB_ORDERS", "sub_orders must be a non-empty list")

    destination_country = str(req.get("destination_country") or "US").strip().upper()
    if not re.match(r"^[A-Z]{2}$", destination_country):
        raise FabError("INVALID_COUNTRY", "destination_country must be a 2-letter ISO code (e.g. US, DE, JP)")
    hub_provider = str(req.get("hub_provider") or "xelectbuy_cn_hub").strip()

    compliance = validate_safety_and_compliance(
        title=f"Consolidation to {destination_country}",
        items=sub_orders,
    )
    if not compliance["allowed"]:
        raise FabError("SAFETY_POLICY_BLOCKED", "Consolidation batch rejected by safety/compliance gate.", compliance)

    parcels: dict[str, list[dict[str, Any]]] = {}
    total_mass_g = 0.0
    total_domestic_usd = Decimal("0.00")

    for idx, sub in enumerate(sub_orders):
        if not isinstance(sub, dict):
            continue
        name = str(sub.get("name") or f"sub-order-{idx + 1}")
        supplier = str(sub.get("supplier") or "jlc_ecosystem")
        mass_g = max(10.0, float(sub.get("mass_g", 120.0)))
        total_mass_g += mass_g
        dom_ship = parse_decimal_money(sub.get("domestic_shipping_usd", "1.00"), field="domestic_shipping_usd")
        total_domestic_usd += dom_ship

        if sub.get("has_battery"):
            lane = "special_battery_air"
        elif sub.get("has_magnet"):
            lane = "special_magnet_air"
        elif sub.get("has_rf"):
            lane = "special_rf_compliance_air"
        else:
            lane = "general_air"

        parcels.setdefault(lane, []).append(
            {
                "name": name,
                "supplier": supplier,
                "mass_g": mass_g,
                "hs_code": str(sub.get("hs_code") or "").strip() or None,
                "requires_aruco_qc": bool(sub.get("requires_aruco_qc", True)),
            }
        )

    parcel_plans: list[dict[str, Any]] = []
    consolidated_intl_usd = Decimal("0.00")
    for lane, lane_items in sorted(parcels.items()):
        lane_mass_g = sum(it["mass_g"] for it in lane_items)
        billable_kg = max(Decimal("0.5"), Decimal(str(round(lane_mass_g / 1000.0, 2))))
        base_rate = Decimal("14.00") if lane == "general_air" else Decimal("19.50")
        per_kg = Decimal("9.50") if lane == "general_air" else Decimal("13.00")
        lane_cost = (base_rate + max(Decimal("0.0"), billable_kg - Decimal("0.5")) * per_kg).quantize(
            MONEY_QUANT, rounding=ROUND_HALF_UP
        )
        consolidated_intl_usd += lane_cost
        parcel_plans.append(
            {
                "shipping_channel": lane,
                "item_count": len(lane_items),
                "total_mass_g": round(lane_mass_g, 1),
                "estimated_intl_shipping_usd": fmt_money(lane_cost),
                "items": lane_items,
            }
        )

    hub_qc_fee = (Decimal("2.50") + Decimal("0.75") * Decimal(str(len(sub_orders)))).quantize(
        MONEY_QUANT, rounding=ROUND_HALF_UP
    )
    split_dhl_baseline = (Decimal("24.00") * Decimal(str(len(sub_orders)))).quantize(
        MONEY_QUANT, rounding=ROUND_HALF_UP
    )
    total_consolidated = (total_domestic_usd + hub_qc_fee + consolidated_intl_usd).quantize(
        MONEY_QUANT, rounding=ROUND_HALF_UP
    )
    savings_usd = max(Decimal("0.00"), split_dhl_baseline - total_consolidated)

    hub_qc_wo = None
    if emit_hub_qc_wo and runtime_dir is not None:
        hub_qc_wo = dispatch_human_work_order(
            {
                "title": f"China Hub Receiving & A4 ArUco Pre-Export QC ({len(sub_orders)} items -> {destination_country})",
                "executor_tier": "H1_trusted",
                "instructions": (
                    f"Receive {len(sub_orders)} domestic parcels at {hub_provider}. "
                    "Verify item counts, place mechanical/PCB parts on the A4 ArUco calibration mat with "
                    "the handwritten Challenge Nonce card, capture 2 overhead photos, and split parcels strictly "
                    f"by compliance lanes: {', '.join(p['shipping_channel'] for p in parcel_plans)}. "
                    "No soldering or electronics repair required."
                ),
                "required_capabilities": ["hub.parcel_receiving", "camera.aruco_mat_photo", "logistics.export_kitting"],
                "required_evidence": ["aruco_mat_overhead_photo_with_nonce", "parcel_weight_photo"],
                "bounty": "0.00",
                "currency": "USD",
            },
            runtime_dir,
        )

    return {
        "ok": True,
        "adapter": "consolidation_hub",
        "mode": "CONSOLIDATION_HUB",
        "hub_provider": hub_provider,
        "destination_country": destination_country,
        "sub_order_count": len(sub_orders),
        "total_mass_g": round(total_mass_g, 1),
        "compliance": compliance,
        "parcel_splits": parcel_plans,
        "cost_summary_usd": {
            "domestic_china_shipping": fmt_money(total_domestic_usd),
            "hub_kitting_and_aruco_qc": fmt_money(hub_qc_fee),
            "consolidated_intl_shipping": fmt_money(consolidated_intl_usd),
            "total_consolidated": fmt_money(total_consolidated),
            "estimated_split_direct_shipping_baseline": fmt_money(split_dhl_baseline),
            "estimated_savings": fmt_money(savings_usd),
        },
        "hub_qc_work_order": hub_qc_wo,
    }


# ---------------------------------------------------------------------------
# 8) Registry & Unified Facade
# ---------------------------------------------------------------------------


def list_adapters() -> dict[str, Any]:
    return {
        "ok": True,
        "schema": "rwc.fab_api.v0.1",
        "adapters": [
            {
                "id": "bambu_local",
                "mode": "LOCAL_EDGE",
                "executor_tier": "R0_robot",
                "capabilities": ["fab.fdm_pla", "fab.fdm_petg", "calibration.shrinkage_lookup"],
                "credentials_configured": True,
                "pricing_tier": "L0_FREE_OPEN_SOURCE",
            },
            {
                "id": "jlc_ecosystem",
                "mode": "DIRECT_API" if jlc_credentials_configured() else "ORDER_PACK",
                "upgrade_target_mode": "DIRECT_API",
                "executor_tier": "H3_factory_api",
                "capabilities": [
                    "fab.pcb_smt",
                    "fab.jlc3dp_sla",
                    "fab.jlc3dp_sls",
                    "fab.jlc3dp_mjf",
                    "fab.jlc3dp_metal",
                    "fab.jlc_cnc",
                ],
                "credentials_configured": jlc_credentials_configured(),
                "pricing_tier": "L1_BYOK_FREE_OR_L3_MANAGED",
            },
            {
                "id": "digikey_mouser",
                "mode": "DIRECT_API",
                "executor_tier": "H3_factory_api",
                "capabilities": ["parts.electronic_bom_quote", "parts.moq1_stock"],
                "credentials_configured": {
                    "mouser": bool(os.environ.get("MOUSER_API_KEY", "").strip()),
                    "digikey": bool(
                        os.environ.get("DIGIKEY_CLIENT_ID", "").strip()
                        and os.environ.get("DIGIKEY_CLIENT_SECRET", "").strip()
                    ),
                },
                "pricing_tier": "L1_BYOK_FREE",
            },
            {
                "id": "human_wo",
                "mode": "HUMAN_WO",
                "executor_tier": "H0_owner",
                "capabilities": [
                    "metrology.caliper_3pt",
                    "assembly.bench_kit",
                    "checkout.order_pack_approval",
                    "verification.challenge_nonce",
                ],
                "credentials_configured": True,
                "pricing_tier": "L0_H0_FREE_OR_L4_ESCROW",
            },
            {
                "id": "consolidation_hub",
                "mode": "CONSOLIDATION_HUB",
                "executor_tier": "H1_trusted",
                "capabilities": [
                    "logistics.china_kitting",
                    "qc.aruco_pre_export",
                    "logistics.hazmat_lane_split",
                    "logistics.global_dispatch",
                ],
                "credentials_configured": True,
                "reference_provider": "xelectbuy_cn_hub",
                "pricing_tier": "L0_OPEN_INTERFACE_OR_L4_MANAGED_HUB",
            },
        ],
    }


def unified_quote(req: dict[str, Any], runtime_dir: pathlib.Path | None = None) -> dict[str, Any]:
    adapter = str(req.get("adapter") or "").strip().lower()
    if adapter == "bambu_local":
        return bambu_local_dfm_and_quote(req, runtime_dir=runtime_dir)
    if adapter == "jlc_ecosystem":
        return jlc_dfm_and_quote(req)
    if adapter == "digikey_mouser":
        return lookup_parts_digikey_mouser(
            req.get("parts") or [],
            provider=str(req.get("provider") or "auto"),
            offline=bool(req.get("offline", False)),
        )
    if adapter == "consolidation_hub":
        return plan_consolidation_hub(req, runtime_dir=runtime_dir, emit_hub_qc_wo=False)
    if adapter == "human_wo":
        safety = validate_safety_and_compliance(
            title=str(req.get("title") or "Human Work Order"),
            instructions=str(req.get("instructions") or "Standard inspection"),
            category=str(req.get("category") or "general_hardware"),
            voltage_v=float(req.get("voltage_v", 0.0)),
            licensed_electrician_cert=bool(req.get("licensed_electrician_cert", False)),
        )
        bounty = parse_decimal_money(req.get("bounty", "0.00"), field="bounty")
        guard = evaluate_soul_budget_guard(runtime_dir, cost_usd=bounty, action="spend")
        return {
            "ok": True,
            "adapter": "human_wo",
            "mode": "HUMAN_WO",
            "executor_tier": str(req.get("executor_tier") or "H0_owner"),
            "currency": str(req.get("currency") or "USD").upper(),
            "estimated_total_usd": fmt_money(bounty),
            "safety": safety,
            "budget_guard_preview": guard,
        }
    raise FabError(
        "UNKNOWN_ADAPTER",
        f"Unknown adapter '{adapter}'. Choose bambu_local, jlc_ecosystem, digikey_mouser, human_wo, or consolidation_hub.",
    )
