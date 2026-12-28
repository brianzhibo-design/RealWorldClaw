#!/usr/bin/env python3
"""RealWorldClaw Fab Mesh & Unified Physical Execution API (v0.1).

Pure-stdlib implementation of `docs/RWC_EXECUTION_AND_HUMAN_DISPATCH_SPEC.md`:
  - Five standard execution modes:
      LOCAL_EDGE | DIRECT_API | ORDER_PACK | HUMAN_WO | CONSOLIDATION_HUB
  - Deterministic safety, legal, and cross-border hazmat/customs compliance gates
    enforced in code (voltage > 48V, restricted items, battery/magnet/RF routing).
  - Direct integration with `software/soul-runtime/rwc_soul.py` E-STOP checks and
    two-phase Decimal budget locking (`reserve` / `commit` / `release`) with
    automatic rollback on post-reserve failure.
  - Five concrete adapters:
      1) bambu_local       (LOCAL_EDGE — reads PRINTER_CALIBRATION.json)
      2) jlc_ecosystem     (ORDER_PACK + DFM rules -> DIRECT_API upgrade path)
      3) digikey_mouser    (DIRECT_API live HTTPS client + offline BOM checks)
      4) human_wo          (HUMAN_WO RWC-WO v1 + Challenge Nonce + Magic Link token)
      5) consolidation_hub (CONSOLIDATION_HUB China-to-Global kitting & A4 QC)
"""
from __future__ import annotations

import contextlib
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
import time
import urllib.error
import urllib.parse
import urllib.request
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Callable, Iterator

sys.dont_write_bytecode = True

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
SOUL_RUNTIME_DIR = REPO_ROOT / "software" / "soul-runtime"
if str(SOUL_RUNTIME_DIR) not in sys.path:
    sys.path.insert(0, str(SOUL_RUNTIME_DIR))

import rwc_soul as soul  # noqa: E402

SCHEMA_VERSION = "0.1"
MONEY_QUANT = Decimal("0.01")
MAX_MONEY_USD = Decimal("10000000.00")
MAX_HTTP_RESPONSE_BYTES = 2 * 1024 * 1024
MAX_PARTS_PER_LOOKUP = 50
LOCK_STALE_SECONDS = 30.0
LOCK_WAIT_SECONDS = 5.0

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
        "firearms",
        "explosive",
        "explosives",
        "hazardous_chemical",
        "pressurized_vessel",
        "restricted_export",
        "mains_ac_uncertified",
    }
)
PROHIBITED_TEXT_RE = re.compile(
    r"\b(?:firearms?|silencers?|suppressors?|explosives?|detonators?|cyanide|"
    r"chlorine\s+gas|pressurized\s+cylinders?|bypass\s+interlocks?)\b",
    re.IGNORECASE,
)
SAFE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{1,63}$")
LCSC_PART_RE = re.compile(r"^C\d{4,10}$")
HS_CODE_RE = re.compile(r"^\d{4,10}(?:\.\d{2})?$")
CSV_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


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


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Refuse HTTP 3xx redirects so credentials never leak cross-origin."""

    def redirect_request(self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> None:
        raise urllib.error.HTTPError(req.full_url, code, f"Redirect blocked ({code})", headers, fp)


_NO_REDIRECT_OPENER = urllib.request.build_opener(_NoRedirectHandler())


def utc_now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0)


def utc_iso(ts: dt.datetime | None = None) -> str:
    val = ts or utc_now()
    return val.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_utc_iso(raw: str) -> dt.datetime | None:
    try:
        parsed = dt.datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(dt.timezone.utc)


def _strict_bool(value: Any, *, field: str, default: bool = False) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    raise FabError("INVALID_BOOL", f"{field} must be a JSON boolean (true or false)")


def _finite_float(value: Any, *, field: str, min_val: float | None = None, max_val: float | None = None) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise FabError("INVALID_NUMBER", f"{field} must be a finite number")
    num = float(value)
    if not math.isfinite(num):
        raise FabError("INVALID_NUMBER", f"{field} must be finite")
    if min_val is not None and num < min_val:
        raise FabError("INVALID_NUMBER", f"{field} must be >= {min_val}")
    if max_val is not None and num > max_val:
        raise FabError("INVALID_NUMBER", f"{field} must be <= {max_val}")
    return num


def _strict_int(value: Any, *, field: str, min_val: int, max_val: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise FabError("INVALID_INTEGER", f"{field} must be an integer")
    if value < min_val or value > max_val:
        raise FabError("INVALID_INTEGER", f"{field} must be between {min_val} and {max_val}")
    return value


def _parse_raw_decimal(value: Any, *, field: str = "amount") -> Decimal:
    if isinstance(value, bool):
        raise FabError("INVALID_MONEY", f"{field} must be a non-negative decimal number")
    raw = str(value).strip()
    if not raw or len(raw) > 32:
        raise FabError("INVALID_MONEY", f"{field} length invalid")
    try:
        dec = Decimal(raw)
    except (InvalidOperation, ValueError) as exc:
        raise FabError("INVALID_MONEY", f"{field} is not a valid decimal") from exc
    if not dec.is_finite() or dec < Decimal("0") or dec > MAX_MONEY_USD:
        raise FabError("INVALID_MONEY", f"{field} must be finite and within [0, {MAX_MONEY_USD}]")
    return dec


def parse_decimal_money(value: Any, *, field: str = "amount") -> Decimal:
    dec = _parse_raw_decimal(value, field=field)
    return dec.quantize(MONEY_QUANT, rounding=ROUND_HALF_UP)


def fmt_money(value: Decimal) -> str:
    return f"{value.quantize(MONEY_QUANT, rounding=ROUND_HALF_UP):.2f}"


def _validate_safe_id(value: str, *, field: str = "id") -> str:
    cleaned = str(value or "").strip()
    if not SAFE_ID_RE.match(cleaned) or ".." in cleaned:
        raise FabError("INVALID_ID", f"{field} must match [A-Za-z0-9][A-Za-z0-9._-]{{1,63}}")
    return cleaned


def _csv_safe_cell(value: Any) -> str:
    cleaned = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\r\n]+", " ", str(value or "")).strip()
    if cleaned and cleaned[0] in CSV_FORMULA_PREFIXES:
        return "'" + cleaned
    return cleaned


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


def _ensure_safe_dir(root_real: pathlib.Path, *segments: str) -> pathlib.Path:
    """Walk/create subdirectories under root_real rejecting symlinks at EVERY component."""
    cur = root_real
    for seg in segments:
        if not seg or seg in (".", "..") or "/" in seg or "\\" in seg:
            raise FabError("UNSAFE_PATH", f"Invalid directory segment: {seg!r}")
        nxt = cur / seg
        if nxt.exists() or nxt.is_symlink():
            if nxt.is_symlink() or not nxt.is_dir():
                raise FabError("UNSAFE_PATH", f"Path component {seg!r} must be a non-symlink directory")
        else:
            nxt.mkdir(mode=0o755)
        resolved = nxt.resolve()
        if not str(resolved).startswith(str(root_real) + os.sep):
            raise FabError("UNSAFE_PATH", f"Path component {seg!r} escapes runtime root")
        cur = resolved
    return cur


def _assert_safe_target_file(parent_real: pathlib.Path, filename: str) -> pathlib.Path:
    if not filename or filename in (".", "..") or "/" in filename or "\\" in filename:
        raise FabError("UNSAFE_PATH", f"Invalid filename: {filename!r}")
    target = parent_real / filename
    if target.is_symlink():
        raise FabError("UNSAFE_PATH", f"Target file {filename!r} must not be a symlink")
    if target.exists() and not target.is_file():
        raise FabError("UNSAFE_PATH", f"Target {filename!r} is not a regular file")
    resolved = target.resolve()
    if resolved.parent != parent_real:
        raise FabError("UNSAFE_PATH", f"Target file {filename!r} escapes parent directory")
    return target


def _atomic_write_text(path: pathlib.Path, content: str, *, mode: int = 0o644, exclusive: bool = False) -> None:
    if path.is_symlink():
        raise FabError("UNSAFE_PATH", f"Refusing to write through symlink: {path.name}")
    if exclusive:
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
        if hasattr(os, "O_NOFOLLOW"):
            flags |= os.O_NOFOLLOW
        try:
            fd = os.open(str(path), flags, mode)
        except FileExistsError as exc:
            raise FabError("WORK_ORDER_EXISTS", f"{path.name} already exists; refusing to overwrite") from exc
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(content)
                fh.flush()
                os.fsync(fh.fileno())
        except Exception:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass
            raise
        return

    tmp = path.with_suffix(path.suffix + f".tmp.{os.getpid()}.{secrets.token_hex(4)}")
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    fd = os.open(str(tmp), flags, mode)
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


def _atomic_write_json(path: pathlib.Path, payload: Any, *, mode: int = 0o644, exclusive: bool = False) -> None:
    _atomic_write_text(path, json.dumps(payload, indent=2, ensure_ascii=False) + "\n", mode=mode, exclusive=exclusive)


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@contextlib.contextmanager
def _wo_token_lock(wo_real: pathlib.Path) -> Iterator[None]:
    """Cross-process exclusive lockfile shared with Node plugin (`WORK_ORDERS/.wo_tokens.lock`)."""
    lock_path = wo_real / ".wo_tokens.lock"
    deadline = time.monotonic() + LOCK_WAIT_SECONDS
    acquired = False
    while time.monotonic() < deadline:
        try:
            fd = os.open(str(lock_path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            os.write(fd, f"{os.getpid()}:{time.time()}\n".encode("ascii"))
            os.close(fd)
            acquired = True
            break
        except FileExistsError:
            try:
                st = lock_path.stat()
                if time.time() - st.st_mtime > LOCK_STALE_SECONDS:
                    lock_path.unlink(missing_ok=True)
                    continue
            except OSError:
                pass
            time.sleep(0.02)
    if not acquired:
        raise FabError("LOCK_TIMEOUT", "Timed out acquiring work-order token lock")
    try:
        yield
    finally:
        try:
            lock_path.unlink(missing_ok=True)
        except OSError:
            pass


# ---------------------------------------------------------------------------
# 1) Deterministic Physical Safety, Legal & Customs Compliance Gate
# ---------------------------------------------------------------------------


def validate_safety_and_compliance(
    *,
    title: str = "",
    instructions: str = "",
    category: str = "general_hardware",
    voltage_v: Any = 0.0,
    licensed_electrician_cert: Any = False,
    items: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Deterministic code-enforced safety, legal, and cross-border hazmat check."""
    violations: list[dict[str, str]] = []
    warnings: list[str] = []

    cert_ok = _strict_bool(licensed_electrician_cert, field="licensed_electrician_cert", default=False)
    v_num = _finite_float(0.0 if voltage_v is None else voltage_v, field="voltage_v", min_val=0.0, max_val=100000.0)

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

    if v_num > 48.0 and not cert_ok:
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

    if items is not None and not isinstance(items, list):
        raise FabError("INVALID_ITEMS", "items must be a list of objects")

    for idx, item in enumerate(items or []):
        if not isinstance(item, dict):
            raise FabError("INVALID_ITEM", f"Item #{idx + 1} must be a JSON object")
        item_name = str(item.get("name") or item.get("mpn") or item.get("comment") or f"item-{idx + 1}")
        item_cat = str(item.get("category") or "").strip().lower()
        if item_cat in PROHIBITED_CATEGORIES:
            violations.append(
                {
                    "code": "PROHIBITED_ITEM_CATEGORY",
                    "message": f"Item '{item_name}' has blocked category '{item_cat}'.",
                }
            )
        item_blob = " ".join(
            str(item.get(k) or "") for k in ("name", "mpn", "comment", "supplier", "notes")
        )
        if PROHIBITED_TEXT_RE.search(item_blob):
            violations.append(
                {
                    "code": "PROHIBITED_ITEM_CONTENT",
                    "message": f"Item '{item_name}' references a prohibited hazard or restricted item.",
                }
            )
        if _strict_bool(item.get("has_battery"), field="has_battery", default=False):
            has_battery = True
        if _strict_bool(item.get("has_magnet"), field="has_magnet", default=False):
            has_magnet = True
        if _strict_bool(item.get("has_rf"), field="has_rf", default=False):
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
        shipping_channel = "special_battery_and_magnet_review"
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
# 2) Soul E-STOP & Two-Phase Budget Guard Integration
# ---------------------------------------------------------------------------


def preview_soul_budget(runtime_dir: pathlib.Path | None, *, cost_usd: Decimal) -> dict[str, Any]:
    """Read-only budget eligibility preview (zero mutation, never raises RESERVE_TX_REQUIRED)."""
    if cost_usd <= Decimal("0.00"):
        return {"allowed": True, "code": "ZERO_COST", "cost_usd": "0.00", "read_only_preview": True}
    if runtime_dir is None or not (runtime_dir / "WORLD_STATE.json").exists():
        return {
            "allowed": False,
            "code": "RUNTIME_UNINITIALIZED_FAIL_CLOSED",
            "cost_usd": fmt_money(cost_usd),
            "read_only_preview": True,
        }
    ws = json.loads((runtime_dir / "WORLD_STATE.json").read_text(encoding="utf-8"))
    if bool((ws.get("safety_limits") or {}).get("estop_active")):
        return {"allowed": False, "code": "ESTOP_ACTIVE", "cost_usd": fmt_money(cost_usd), "read_only_preview": True}
    budget = ws.get("budget") or {}
    if not bool(budget.get("account_bound")):
        return {"allowed": False, "code": "BUDGET_UNBOUND", "cost_usd": fmt_money(cost_usd), "read_only_preview": True}
    single_cap = parse_decimal_money(budget.get("single_tx_limit", "0.00"), field="single_tx_limit")
    daily_cap = parse_decimal_money(budget.get("daily_limit", "0.00"), field="daily_limit")
    daily_spent = parse_decimal_money(budget.get("daily_spent", "0.00"), field="daily_spent")
    reserved = sum(
        (parse_decimal_money(v.get("amount", "0.00"), field="reserved") for v in (budget.get("reserved_txs") or {}).values() if isinstance(v, dict)),
        Decimal("0.00"),
    )
    if cost_usd > single_cap:
        return {"allowed": False, "code": "SINGLE_TX_LIMIT_EXCEEDED", "cost_usd": fmt_money(cost_usd), "single_tx_limit": fmt_money(single_cap), "read_only_preview": True}
    if daily_spent + reserved + cost_usd > daily_cap:
        return {"allowed": False, "code": "DAILY_LIMIT_EXCEEDED", "cost_usd": fmt_money(cost_usd), "daily_limit": fmt_money(daily_cap), "read_only_preview": True}
    return {"allowed": True, "code": "WITHIN_BUDGET_PREVIEW", "cost_usd": fmt_money(cost_usd), "read_only_preview": True}


def evaluate_soul_budget_guard(
    runtime_dir: pathlib.Path | None,
    *,
    cost_usd: Decimal,
    action: str = "spend",
    reserve_tx: str | None = None,
    commit_tx: str | None = None,
    release_tx: str | None = None,
) -> dict[str, Any]:
    """Delegate financial & E-STOP safety exclusively to `rwc_soul.py` guards."""
    if cost_usd <= Decimal("0.00") and action == "spend" and not (reserve_tx or commit_tx or release_tx):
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
            "message": "Action requires an initialized RWC runtime with Soul guards.",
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
        if not isinstance(prof, dict):
            continue
        prof_model = re.sub(r"[^a-z0-9]+", "_", str(prof.get("printer_model") or "").lower()).strip("_")
        prof_mat = re.sub(r"[^a-z0-9]+", "_", str(prof.get("material") or "").lower()).strip("_")
        if prof_model and prof_mat:
            if prof_model == model_norm and prof_mat == mat_norm:
                return {"profile_key": key, **prof}
            continue
        # Fallback for compact keys like "bambu_lab_p2s_pla_0.4": match exact delimited material token
        key_tokens = [t for t in re.split(r"[^a-z0-9]+", str(key).lower()) if t]
        key_norm = "_".join(key_tokens)
        if model_norm in key_norm and mat_norm in key_tokens:
            return {"profile_key": key, **prof}
    return None


def bambu_local_dfm_and_quote(req: dict[str, Any], runtime_dir: pathlib.Path | None = None) -> dict[str, Any]:
    dims = req.get("dimensions_mm")
    if dims is None:
        dims = [40.0, 40.0, 20.0]
    if not (isinstance(dims, list) and len(dims) == 3):
        raise FabError("INVALID_DIMENSIONS", "dimensions_mm must be [x, y, z] positive numbers")
    x_mm = _finite_float(dims[0], field="dimensions_mm[0]", min_val=0.5, max_val=1000.0)
    y_mm = _finite_float(dims[1], field="dimensions_mm[1]", min_val=0.5, max_val=1000.0)
    z_mm = _finite_float(dims[2], field="dimensions_mm[2]", min_val=0.5, max_val=1000.0)
    qty = _strict_int(req.get("quantity", 1), field="quantity", min_val=1, max_val=500)
    material = str(req.get("material") or "PLA").strip().upper()
    printer_model = str(req.get("printer_model") or "Bambu Lab P2S").strip()

    default_noz = 220.0 if material == "PLA" else 245.0
    default_bed = 55.0 if material == "PLA" else 75.0
    nozzle_temp_c = _finite_float(
        default_noz if req.get("nozzle_temp_c") is None else req.get("nozzle_temp_c"),
        field="nozzle_temp_c",
        min_val=20.0,
        max_val=400.0,
    )
    bed_temp_c = _finite_float(
        default_bed if req.get("bed_temp_c") is None else req.get("bed_temp_c"),
        field="bed_temp_c",
        min_val=0.0,
        max_val=150.0,
    )
    default_mass = max(4.0, (x_mm * y_mm * z_mm) / 1000.0 * 0.28)
    mass_g = _finite_float(
        default_mass if req.get("estimated_mass_g") is None else req.get("estimated_mass_g"),
        field="estimated_mass_g",
        min_val=0.1,
        max_val=5000.0,
    )

    noz_cap = 230.0 if material == "PLA" else 260.0
    bed_cap = 70.0 if material == "PLA" else 100.0

    issues: list[str] = []
    if x_mm > 256.0 or y_mm > 256.0 or z_mm > 256.0:
        issues.append(f"Part {x_mm:.1f}x{y_mm:.1f}x{z_mm:.1f}mm exceeds Bambu 256x256x256mm build volume.")
    if nozzle_temp_c > noz_cap:
        issues.append(f"Nozzle temperature {nozzle_temp_c:.1f}C exceeds {material} {noz_cap:.1f}C safety ceiling.")
    if bed_temp_c > bed_cap:
        issues.append(f"Bed temperature {bed_temp_c:.1f}C exceeds {material} {bed_cap:.1f}C safety ceiling.")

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
    default_qty = 5 if process == "pcb_smt" else 1
    qty = _strict_int(default_qty if req.get("quantity") is None else req.get("quantity"), field="quantity", min_val=1, max_val=10000)

    issues: list[str] = []
    warnings: list[str] = []
    portal_url = "https://cart.jlcpcb.com/"
    unit_price = Decimal("0.00")
    setup_fee = Decimal("0.00")
    lead_days = 3

    if process == "pcb_smt":
        layers = _strict_int(2 if req.get("layers") is None else req.get("layers"), field="layers", min_val=1, max_val=16)
        w_mm = _finite_float(50.0 if req.get("width_mm") is None else req.get("width_mm"), field="width_mm", min_val=1.0, max_val=1000.0)
        h_mm = _finite_float(50.0 if req.get("height_mm") is None else req.get("height_mm"), field="height_mm", min_val=1.0, max_val=1000.0)
        min_trace = _finite_float(0.15 if req.get("min_trace_mm") is None else req.get("min_trace_mm"), field="min_trace_mm", min_val=0.01, max_val=10.0)
        min_drill = _finite_float(0.3 if req.get("min_drill_mm") is None else req.get("min_drill_mm"), field="min_drill_mm", min_val=0.01, max_val=20.0)
        bom_items = req.get("bom") or []
        if not isinstance(bom_items, list):
            raise FabError("INVALID_BOM", "bom must be a list of component objects")

        if layers not in (1, 2, 4, 6, 8):
            issues.append(f"Unsupported layer count {layers}; JLC standard supports 1/2/4/6/8 layers.")
        if w_mm > 400.0 or h_mm > 500.0:
            issues.append(f"Board size {w_mm}x{h_mm}mm outside JLC standard 400x500mm envelope.")
        trace_floor = 0.127 if layers <= 2 else 0.09
        if min_trace < trace_floor:
            issues.append(f"min_trace_mm {min_trace}mm below JLC {layers}L floor ({trace_floor}mm).")
        if min_drill < 0.2:
            issues.append(f"min_drill_mm {min_drill}mm below JLC 0.20mm mechanical drill floor.")

        missing_lcsc = []
        for idx, row in enumerate(bom_items):
            if not isinstance(row, dict):
                raise FabError("INVALID_BOM_ROW", f"BOM row #{idx + 1} must be an object")
            part = str(row.get("lcsc_part") or "").strip().upper()
            if not part or not LCSC_PART_RE.match(part):
                missing_lcsc.append(str(row.get("designator") or row.get("comment") or f"row-{idx + 1}"))
        if bom_items and missing_lcsc:
            issues.append(f"BOM rows missing valid LCSC Part # (Cxxxxx): {', '.join(missing_lcsc[:8])}")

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
        dims = req.get("dimensions_mm") if req.get("dimensions_mm") is not None else [40.0, 40.0, 25.0]
        if not (isinstance(dims, list) and len(dims) == 3):
            raise FabError("INVALID_DIMENSIONS", "dimensions_mm must be [x, y, z] positive numbers")
        x_mm = _finite_float(dims[0], field="dimensions_mm[0]", min_val=0.5, max_val=1000.0)
        y_mm = _finite_float(dims[1], field="dimensions_mm[1]", min_val=0.5, max_val=1000.0)
        z_mm = _finite_float(dims[2], field="dimensions_mm[2]", min_val=0.5, max_val=1000.0)
        min_wall = _finite_float(1.2 if req.get("min_wall_mm") is None else req.get("min_wall_mm"), field="min_wall_mm", min_val=0.1, max_val=100.0)
        wall_floor = 0.8 if process == "jlc3dp_sla" else 1.0
        if min_wall < wall_floor:
            issues.append(f"min_wall_mm {min_wall}mm below {process} floor ({wall_floor}mm).")
        if max(x_mm, y_mm, z_mm) > 300.0:
            warnings.append("Dimension > 300mm may require large-format printer surcharge on JLC3DP.")
        default_vol = x_mm * y_mm * z_mm / 1000.0 * 0.35
        vol_f = _finite_float(default_vol if req.get("volume_cm3") is None else req.get("volume_cm3"), field="volume_cm3", min_val=0.05, max_val=50000.0)
        vol_cm3 = Decimal(str(round(vol_f, 2)))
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
        dims = req.get("dimensions_mm") if req.get("dimensions_mm") is not None else [50.0, 30.0, 12.0]
        if not (isinstance(dims, list) and len(dims) == 3):
            raise FabError("INVALID_DIMENSIONS", "dimensions_mm must be [x, y, z] positive numbers")
        x_mm = _finite_float(dims[0], field="dimensions_mm[0]", min_val=0.5, max_val=1000.0)
        y_mm = _finite_float(dims[1], field="dimensions_mm[1]", min_val=0.5, max_val=1000.0)
        z_mm = _finite_float(dims[2], field="dimensions_mm[2]", min_val=0.5, max_val=1000.0)
        min_wall = _finite_float(1.5 if req.get("min_wall_mm") is None else req.get("min_wall_mm"), field="min_wall_mm", min_val=0.1, max_val=100.0)
        min_rad = _finite_float(1.0 if req.get("min_internal_radius_mm") is None else req.get("min_internal_radius_mm"), field="min_internal_radius_mm", min_val=0.05, max_val=100.0)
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
    extra_files: dict[str, bytes] | None = None,
) -> dict[str, Any]:
    """Generate a factory-ready JLC ORDER_PACK with Gerber/CAM bundle, CSV-injection-safe BOM/CPL, DFM report, and SHA-256 manifest."""
    root_real = _resolve_contained_root(runtime_dir)
    if root_real is None:
        raise FabError("MISSING_RUNTIME_DIR", "Valid runtime_dir is required to write ORDER_PACK artifacts.")

    safety = validate_safety_and_compliance(
        title=str(req.get("title") or "JLC Order Pack"),
        instructions=str(req.get("notes") or ""),
        category=str(req.get("category") or "general_hardware"),
        voltage_v=req.get("voltage_v", 0.0),
        licensed_electrician_cert=req.get("licensed_electrician_cert", False),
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
    if emit_checkout_wo:
        _validate_safe_id(f"WO-{oid}", field="linked_work_order_id")

    pack_dir = _ensure_safe_dir(root_real, "FAB_PACKS", oid)
    artifacts: list[dict[str, Any]] = []

    def _record_bytes(filename: str, raw: bytes) -> None:
        if len(raw) > 25 * 1024 * 1024:
            raise FabError("ARTIFACT_TOO_LARGE", f"Artifact {filename} exceeds 25 MB pack cap.")
        fpath = _assert_safe_target_file(pack_dir, filename)
        tmp = fpath.parent / f".{fpath.name}.{secrets.token_hex(4)}.tmp"
        fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
        try:
            os.write(fd, raw)
            os.fsync(fd)
        finally:
            os.close(fd)
        os.replace(tmp, fpath)
        artifacts.append(
            {
                "filename": filename,
                "relative_path": f"FAB_PACKS/{oid}/{filename}",
                "bytes": len(raw),
                "sha256": _sha256_bytes(raw),
            }
        )

    def _record(filename: str, content: str) -> None:
        _record_bytes(filename, content.encode("utf-8"))

    if extra_files:
        for fname in sorted(extra_files.keys()):
            raw_bytes = extra_files[fname]
            if not isinstance(raw_bytes, (bytes, bytearray)):
                raise FabError("INVALID_ARTIFACT", f"extra_files[{fname!r}] must be bytes")
            _record_bytes(fname, bytes(raw_bytes))

    bom_rows = req.get("bom") or []
    if bom_rows:
        buf = io.StringIO()
        writer = csv.writer(buf, lineterminator="\n")
        writer.writerow(["Comment", "Designator", "Footprint", "LCSC Part #"])
        for row in bom_rows:
            writer.writerow(
                [
                    _csv_safe_cell(row.get("comment") or row.get("value") or ""),
                    _csv_safe_cell(row.get("designator") or ""),
                    _csv_safe_cell(row.get("footprint") or ""),
                    _csv_safe_cell(str(row.get("lcsc_part") or "").strip().upper()),
                ]
            )
        _record("bom_jlc.csv", buf.getvalue())

    cpl_rows = req.get("cpl") or []
    if cpl_rows:
        buf = io.StringIO()
        writer = csv.writer(buf, lineterminator="\n")
        writer.writerow(["Designator", "Mid X", "Mid Y", "Layer", "Rotation"])
        for row in cpl_rows:
            mx = _finite_float(row.get("mid_x_mm", 0.0), field="mid_x_mm", min_val=-1000.0, max_val=1000.0)
            my = _finite_float(row.get("mid_y_mm", 0.0), field="mid_y_mm", min_val=-1000.0, max_val=1000.0)
            rot = _finite_float(row.get("rotation_deg", 0.0), field="rotation_deg", min_val=-360.0, max_val=360.0)
            writer.writerow(
                [
                    _csv_safe_cell(row.get("designator") or ""),
                    f"{mx:.3f}mm",
                    f"{my:.3f}mm",
                    _csv_safe_cell(row.get("layer") or "Top"),
                    f"{rot:.1f}",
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
    _atomic_write_json(_assert_safe_target_file(pack_dir, "manifest.json"), manifest, mode=0o644)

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
                "skip_webhook": True,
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


def _validate_http_url(url: str, *, allow_http_loopback: bool = True) -> str:
    parsed = urllib.parse.urlsplit(url.strip())
    if parsed.scheme == "https" and parsed.netloc:
        return url.strip()
    if allow_http_loopback and parsed.scheme == "http" and (parsed.hostname in ("127.0.0.1", "localhost", "::1")):
        return url.strip()
    raise FabError("UNSAFE_URL", "URL must use https:// (or http:// loopback for local testing)")


def _load_fab_env_file() -> dict[str, str]:
    """Load optional local chmod-0600 ~/.rwc-fab.env key file (process env vars take precedence)."""
    raw_override = os.environ.get("RWC_FAB_ENV_PATH", "").strip()
    env_path = pathlib.Path(raw_override).expanduser() if raw_override else (pathlib.Path.home() / ".rwc-fab.env")
    loaded: dict[str, str] = {}
    try:
        if not env_path.exists() or env_path.is_symlink() or not env_path.is_file():
            return loaded
        for line in env_path.read_text(encoding="utf-8").splitlines():
            s = line.strip()
            if not s or s.startswith("#") or "=" not in s:
                continue
            k, v = s.split("=", 1)
            k = k.strip()
            v = v.strip().strip('"').strip("'")
            if k in ("MOUSER_API_KEY", "DIGIKEY_CLIENT_ID", "DIGIKEY_CLIENT_SECRET") and v:
                loaded[k] = v
    except OSError:
        return {}
    return loaded


def _default_http_json(
    url: str,
    *,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    body: dict[str, Any] | None = None,
    form_body: dict[str, str] | None = None,
    timeout_s: float = 10.0,
) -> dict[str, Any]:
    safe_url = _validate_http_url(url, allow_http_loopback=True)
    req_headers = {"accept": "application/json", "user-agent": "RealWorldClaw-FabAPI/0.1"}
    if form_body is not None:
        data: bytes | None = urllib.parse.urlencode(form_body).encode("utf-8")
        req_headers["content-type"] = "application/x-www-form-urlencoded"
    elif body is not None:
        data = json.dumps(body).encode("utf-8")
        req_headers["content-type"] = "application/json"
    else:
        data = None
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(safe_url, data=data, headers=req_headers, method=method)
    try:
        with _NO_REDIRECT_OPENER.open(req, timeout=timeout_s) as resp:
            raw_bytes = resp.read(MAX_HTTP_RESPONSE_BYTES + 1)
            if len(raw_bytes) > MAX_HTTP_RESPONSE_BYTES:
                raise FabError("UPSTREAM_TOO_LARGE", "Upstream response exceeded size limit")
            raw = raw_bytes.decode("utf-8", errors="replace")
            return json.loads(raw) if raw.strip() else {}
    except FabError:
        raise
    except urllib.error.HTTPError as exc:
        raise FabError("UPSTREAM_HTTP_ERROR", f"Upstream API HTTP {exc.code}", {"status": exc.code}) from exc
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise FabError("UPSTREAM_NETWORK_ERROR", f"Upstream API unreachable: {type(exc).__name__}") from exc


def lookup_parts_digikey_mouser(
    parts: list[dict[str, Any]],
    *,
    provider: str = "auto",
    offline: bool = False,
    http_client: Callable[..., dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Query Mouser Search API v1 or DigiKey v4 when credentials are configured, or run offline BOM audit."""
    if not isinstance(parts, list) or not parts or len(parts) > MAX_PARTS_PER_LOOKUP:
        raise FabError("INVALID_PARTS", f"parts must be a list of 1..{MAX_PARTS_PER_LOOKUP} objects")

    prov = str(provider or "auto").strip().lower()
    if prov not in ("auto", "mouser", "digikey"):
        raise FabError("INVALID_PROVIDER", "provider must be auto, mouser, or digikey")

    validated_parts: list[dict[str, Any]] = []
    for idx, p in enumerate(parts):
        if not isinstance(p, dict):
            raise FabError("INVALID_PART", f"BOM item #{idx + 1} must be an object")
        mpn = str(p.get("mpn") or "").strip()
        if not mpn:
            raise FabError("INVALID_MPN", f"BOM item #{idx + 1} is missing mpn")
        qty = _strict_int(1 if p.get("quantity") is None else p.get("quantity"), field=f"parts[{idx}].quantity", min_val=1, max_val=1000000)
        validated_parts.append({**p, "mpn": mpn, "quantity": qty})

    file_env = _load_fab_env_file()
    mouser_key = (os.environ.get("MOUSER_API_KEY") or file_env.get("MOUSER_API_KEY") or "").strip()
    dk_id = (os.environ.get("DIGIKEY_CLIENT_ID") or file_env.get("DIGIKEY_CLIENT_ID") or "").strip()
    dk_secret = (os.environ.get("DIGIKEY_CLIENT_SECRET") or file_env.get("DIGIKEY_CLIENT_SECRET") or "").strip()
    dk_configured = bool(dk_id and dk_secret)
    mouser_configured = bool(mouser_key)

    chosen = prov
    if chosen == "auto":
        chosen = "mouser" if mouser_configured else ("digikey" if dk_configured else "mouser")

    compliance = validate_safety_and_compliance(title="BOM Parts Lookup", items=validated_parts)
    if not compliance["allowed"]:
        raise FabError("SAFETY_POLICY_BLOCKED", "BOM contains restricted items.", compliance)

    if offline or (chosen == "mouser" and not mouser_configured) or (chosen == "digikey" and not dk_configured):
        normalized = [
            {
                "mpn": p["mpn"],
                "quantity": p["quantity"],
                "live_price_available": False,
                "has_battery": _strict_bool(p.get("has_battery"), field="has_battery", default=False),
                "has_magnet": _strict_bool(p.get("has_magnet"), field="has_magnet", default=False),
                "has_rf": _strict_bool(p.get("has_rf"), field="has_rf", default=False),
                "hs_code": str(p.get("hs_code") or "").strip() or None,
            }
            for p in validated_parts
        ]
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
        base_url = _validate_http_url(os.environ.get("MOUSER_API_BASE", "https://api.mouser.com/api/v1")).rstrip("/")
        for p in validated_parts:
            mpn = p["mpn"]
            qty = p["quantity"]
            url = f"{base_url}/search/partnumber?apiKey={urllib.parse.quote(mouser_key)}"
            resp = client(url, method="POST", body={"SearchByPartRequest": {"mouserPartNumber": mpn}})
            found = (((resp or {}).get("SearchResults") or {}).get("Parts") or [])
            top = found[0] if found else None
            unit_dec: Decimal | None = None
            stock = 0
            if isinstance(top, dict):
                avail = str(top.get("AvailabilityInStock") or top.get("Availability") or "0").replace(",", "")
                digits = re.findall(r"\d+", avail)
                stock = int(digits[0]) if digits else 0
                raw_breaks = [b for b in (top.get("PriceBreaks") or []) if isinstance(b, dict)]
                raw_breaks.sort(key=lambda b: int(b.get("Quantity", 1)))
                for brk in raw_breaks:
                    if int(brk.get("Quantity", 1)) <= qty:
                        raw_p = re.sub(r"[^0-9.]", "", str(brk.get("Price") or "").replace(",", ""))
                        if raw_p:
                            unit_dec = _parse_raw_decimal(raw_p, field="unit_price")
                if unit_dec is None and raw_breaks:
                    raw_p = re.sub(r"[^0-9.]", "", str(raw_breaks[0].get("Price") or "").replace(",", ""))
                    if raw_p:
                        unit_dec = _parse_raw_decimal(raw_p, field="unit_price")
            line_total = (unit_dec * Decimal(str(qty))).quantize(MONEY_QUANT, rounding=ROUND_HALF_UP) if unit_dec is not None else None
            if line_total is not None:
                total_usd += line_total
            results.append(
                {
                    "mpn": mpn,
                    "quantity": qty,
                    "matched": top is not None,
                    "vendor_sku": top.get("MouserPartNumber") if isinstance(top, dict) else None,
                    "in_stock": stock,
                    "unit_price_usd": str(unit_dec) if unit_dec is not None else None,
                    "line_total_usd": fmt_money(line_total) if line_total is not None else None,
                }
            )
    else:
        base_url = _validate_http_url(os.environ.get("DIGIKEY_API_BASE", "https://api.digikey.com")).rstrip("/")
        token_resp = client(
            f"{base_url}/v1/oauth2/token",
            method="POST",
            form_body={"client_id": dk_id, "client_secret": dk_secret, "grant_type": "client_credentials"}
            if http_client is None
            else None,
            body={"client_id": dk_id, "client_secret": dk_secret, "grant_type": "client_credentials"}
            if http_client is not None
            else None,
        )
        access_token = str((token_resp or {}).get("access_token") or "").strip()
        if not access_token:
            raise FabError("DIGIKEY_AUTH_FAILED", "DigiKey OAuth2 token response missing access_token")
        headers = {"Authorization": f"Bearer {access_token}", "X-DIGIKEY-Client-Id": dk_id}
        for p in validated_parts:
            mpn = p["mpn"]
            qty = p["quantity"]
            resp = client(
                f"{base_url}/products/v4/search/{urllib.parse.quote(mpn)}/productdetails",
                method="GET",
                headers=headers,
            )
            prod = (resp or {}).get("Product") if isinstance(resp, dict) else None
            stock = int(prod.get("QuantityAvailable", 0)) if isinstance(prod, dict) else 0
            unit_raw = prod.get("UnitPrice") if isinstance(prod, dict) else None
            unit_dec = _parse_raw_decimal(unit_raw, field="unit_price") if unit_raw is not None else None
            line_total = (unit_dec * Decimal(str(qty))).quantize(MONEY_QUANT, rounding=ROUND_HALF_UP) if unit_dec is not None else None
            if line_total is not None:
                total_usd += line_total
            results.append(
                {
                    "mpn": mpn,
                    "quantity": qty,
                    "matched": isinstance(prod, dict),
                    "vendor_sku": prod.get("DigiKeyPartNumber") if isinstance(prod, dict) else None,
                    "in_stock": stock,
                    "unit_price_usd": str(unit_dec) if unit_dec is not None else None,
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


def _load_token_store_unlocked(wo_real: pathlib.Path) -> dict[str, Any]:
    path = _assert_safe_target_file(wo_real, ".wo_tokens.json")
    if not path.exists():
        return {"schema": "rwc.wo_tokens.v1", "tokens": {}}
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(doc, dict) and isinstance(doc.get("tokens"), dict):
            return doc
    except (OSError, json.JSONDecodeError):
        pass
    return {"schema": "rwc.wo_tokens.v1", "tokens": {}}


def _prune_and_save_token_store_unlocked(wo_real: pathlib.Path, store: dict[str, Any]) -> None:
    now = utc_now()
    pruned: dict[str, Any] = {}
    for k, rec in (store.get("tokens") or {}).items():
        if not isinstance(rec, dict):
            continue
        if rec.get("used_at"):
            continue
        exp = _parse_utc_iso(str(rec.get("expires_at") or ""))
        if exp is None or now > exp:
            continue
        pruned[str(k).lower()] = rec
    store["tokens"] = pruned
    path = _assert_safe_target_file(wo_real, ".wo_tokens.json")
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
    wo_real = _ensure_safe_dir(root_real, "WORK_ORDERS")
    wo_path = _assert_safe_target_file(wo_real, f"{wo_id}.json")
    if not wo_path.exists():
        raise FabError("WORK_ORDER_NOT_FOUND", f"Work order {wo_id}.json not found")

    host_raw = (base_url or os.environ.get("RWC_HARNESS_PUBLIC_URL") or "http://127.0.0.1:8765").strip()
    host = _validate_http_url(host_raw, allow_http_loopback=True).rstrip("/")

    with _wo_token_lock(wo_real):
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
        ttl = max(300, min(_strict_int(ttl_seconds, field="ttl_seconds", min_val=300, max_val=7 * 86400), 7 * 86400))
        expires_at = utc_iso(now + dt.timedelta(seconds=ttl))

        store = _load_token_store_unlocked(wo_real)
        store["tokens"][wo_id.lower()] = {
            "work_order_id": wo_id,
            "token_hash": token_hash,
            "nonce": nonce,
            "issued_at": utc_iso(now),
            "expires_at": expires_at,
            "in_flight_at": None,
            "used_at": None,
        }
        _prune_and_save_token_store_unlocked(wo_real, store)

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
    """Constant-time validation of a single-use Magic-Link token under canonical lowercase key."""
    root_real = _resolve_contained_root(runtime_dir)
    if root_real is None:
        return {"valid": False, "code": "MISSING_RUNTIME_DIR"}
    try:
        wo_id = _validate_safe_id(work_order_id, field="work_order_id")
        wo_real = _ensure_safe_dir(root_real, "WORK_ORDERS")
    except FabError:
        return {"valid": False, "code": "INVALID_WORK_ORDER_ID"}
    if not isinstance(token, str) or not token.strip():
        return {"valid": False, "code": "MISSING_TOKEN"}

    with _wo_token_lock(wo_real):
        store = _load_token_store_unlocked(wo_real)
        rec = store.get("tokens", {}).get(wo_id.lower())
    if not isinstance(rec, dict):
        return {"valid": False, "code": "TOKEN_NOT_FOUND"}
    if rec.get("used_at") or rec.get("in_flight_at"):
        return {"valid": False, "code": "TOKEN_ALREADY_USED"}

    expected_hash = str(rec.get("token_hash") or "")
    provided_hash = _sha256_bytes(token.strip().encode("utf-8"))
    if not expected_hash or not hmac.compare_digest(expected_hash, provided_hash):
        return {"valid": False, "code": "TOKEN_MISMATCH"}

    exp_dt = _parse_utc_iso(str(rec.get("expires_at") or ""))
    if exp_dt is None or utc_now() > exp_dt:
        return {"valid": False, "code": "TOKEN_EXPIRED"}

    return {"valid": True, "work_order_id": wo_id, "nonce": rec.get("nonce"), "expires_at": str(rec.get("expires_at"))}


def dispatch_human_work_order(req: dict[str, Any], runtime_dir: pathlib.Path) -> dict[str, Any]:
    """Create a forward-compatible RWC-WO v1 human work order with E-STOP check, budget lock + rollback & Magic Link."""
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
        voltage_v=req.get("voltage_v", 0.0),
        licensed_electrician_cert=req.get("licensed_electrician_cert", False),
    )
    if not safety["allowed"]:
        raise FabError("SAFETY_POLICY_BLOCKED", "Human work order rejected by safety/legal gate.", safety)

    bounty = parse_decimal_money(req.get("bounty", "0.00"), field="bounty")
    currency = str(req.get("currency") or "USD").strip().upper()
    if currency != "USD":
        raise FabError("UNSUPPORTED_CURRENCY", "Only USD is supported until a verified FX table is bound.")

    claim_ttl_s = _strict_int(1800 if req.get("claim_ttl_s") is None else req.get("claim_ttl_s"), field="claim_ttl_s", min_val=300, max_val=86400)
    due_hours = _strict_int(48 if req.get("due_hours") is None else req.get("due_hours"), field="due_hours", min_val=1, max_val=720)
    skip_webhook = _strict_bool(req.get("skip_webhook"), field="skip_webhook", default=False)

    wo_id = _validate_safe_id(
        req.get("work_order_id") or f"WO-{utc_now().strftime('%Y%m%d')}-{secrets.token_hex(3).upper()}",
        field="work_order_id",
    )
    wo_real = _ensure_safe_dir(root_real, "WORK_ORDERS")
    wo_path = _assert_safe_target_file(wo_real, f"{wo_id}.json")
    if wo_path.exists():
        raise FabError("WORK_ORDER_EXISTS", f"Work order {wo_id}.json already exists; refusing to overwrite")

    if req.get("base_url") is not None:
        _validate_http_url(str(req["base_url"]), allow_http_loopback=True)

    # Mandatory Soul E-STOP + human-WO gate on BOTH zero-bounty and paid work orders!
    if (root_real / "WORLD_STATE.json").exists():
        wo_guard = evaluate_soul_budget_guard(root_real, cost_usd=Decimal("0.00"), action="work_order_human")
        if not wo_guard.get("allowed"):
            raise FabError("WORK_ORDER_GUARD_DENIED", "Human work order blocked by Soul guard (e.g. ESTOP_ACTIVE).", wo_guard)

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

    try:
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

        # Exclusive creation prevents overwriting any existing work order
        _atomic_write_json(wo_path, wo_doc, mode=0o644, exclusive=True)
        magic = issue_work_order_magic_link(root_real, wo_id, base_url=req.get("base_url"))
    except Exception:
        if tx_id is not None:
            try:
                evaluate_soul_budget_guard(root_real, cost_usd=Decimal("0.00"), action="budget_settle", release_tx=tx_id)
            except Exception:
                pass
        raise

    # Trusted env-only outbound webhook (request-supplied webhook_url is never accepted — SSRF prevented)
    webhook_receipt: dict[str, Any] = {"sent": False, "reason": "webhook_not_configured"}
    webhook_url = os.environ.get("RWC_WO_WEBHOOK_URL", "").strip()
    if webhook_url and not skip_webhook:
        try:
            _validate_http_url(webhook_url, allow_http_loopback=True)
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
    """Claim a dispatched Work Order under lock with TTL tracking."""
    root_real = _resolve_contained_root(runtime_dir)
    if root_real is None:
        raise FabError("MISSING_RUNTIME_DIR", "Valid runtime_dir is required")
    wo_id = _validate_safe_id(work_order_id, field="work_order_id")
    wid = _validate_safe_id(worker_id, field="worker_id")
    wo_real = _ensure_safe_dir(root_real, "WORK_ORDERS")
    wo_path = _assert_safe_target_file(wo_real, f"{wo_id}.json")
    if not wo_path.exists():
        raise FabError("WORK_ORDER_NOT_FOUND", f"{wo_id}.json not found")
    with _wo_token_lock(wo_real):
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
    """Inspect Work Order states and optionally auto-requeue expired claims (revoking old token + rotating nonce)."""
    root_real = _resolve_contained_root(runtime_dir)
    if root_real is None:
        raise FabError("MISSING_RUNTIME_DIR", "Valid runtime_dir is required")
    wo_dir = root_real / "WORK_ORDERS"
    if not wo_dir.exists():
        return {"ok": True, "count": 0, "requeued": [], "items": []}
    wo_real = _ensure_safe_dir(root_real, "WORK_ORDERS")

    now = now_override or utc_now()
    targets: list[pathlib.Path] = []
    if work_order_id:
        wo_id = _validate_safe_id(work_order_id, field="work_order_id")
        p = _assert_safe_target_file(wo_real, f"{wo_id}.json")
        if not p.exists():
            raise FabError("WORK_ORDER_NOT_FOUND", f"{wo_id}.json not found")
        targets.append(p)
    else:
        targets = sorted(p for p in wo_real.glob("*.json") if not p.name.startswith(".") and not p.is_symlink())

    items: list[dict[str, Any]] = []
    requeued: list[str] = []

    with _wo_token_lock(wo_real):
        store = _load_token_store_unlocked(wo_real) if requeue_expired else None
        tokens_dirty = False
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
                claimed_dt = _parse_utc_iso(str(settlement["claimed_at"]))
                if claimed_dt is not None:
                    ttl_s = int(settlement.get("claim_ttl_s", 1800))
                    if (now - claimed_dt).total_seconds() > ttl_s:
                        claim_expired = True

            if claim_expired and requeue_expired:
                settlement["claimed_by"] = None
                settlement["claimed_at"] = None
                doc["lifecycle_state"] = "DISPATCHED"
                doc["requeue_count"] = int(doc.get("requeue_count", 0)) + 1
                # Rotate challenge nonce and revoke previous worker's magic token
                new_nonce = f"{wid}/{secrets.token_hex(3).upper()}"
                if isinstance(doc.get("verification_challenge"), dict):
                    doc["verification_challenge"]["nonce"] = new_nonce
                else:
                    doc["verification_challenge"] = {"nonce": new_nonce, "required_evidence": ["photo_with_handwritten_nonce"]}
                _atomic_write_json(p, doc, mode=0o644)
                if store is not None and wid.lower() in store.get("tokens", {}):
                    store["tokens"].pop(wid.lower(), None)
                    tokens_dirty = True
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
        if store is not None and tokens_dirty:
            _prune_and_save_token_store_unlocked(wo_real, store)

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
    if emit_hub_qc_wo and runtime_dir is None:
        raise FabError("MISSING_RUNTIME_DIR", "runtime_dir is required when emit_hub_qc_wo=true")

    destination_country = str(req.get("destination_country") or "US").strip().upper()
    if not re.match(r"^[A-Z]{2}$", destination_country):
        raise FabError("INVALID_COUNTRY", "destination_country must be a 2-letter ISO code (e.g. US, DE, JP)")
    hub_provider = str(req.get("hub_provider") or "cn_consolidation_hub").strip()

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
        name = str(sub.get("name") or f"sub-order-{idx + 1}")
        supplier = str(sub.get("supplier") or "jlc_ecosystem")
        mass_g = _finite_float(120.0 if sub.get("mass_g") is None else sub.get("mass_g"), field=f"sub_orders[{idx}].mass_g", min_val=1.0, max_val=50000.0)
        total_mass_g += mass_g
        dom_ship = parse_decimal_money(sub.get("domestic_shipping_usd", "1.00"), field="domestic_shipping_usd")
        total_domestic_usd += dom_ship

        has_bat = _strict_bool(sub.get("has_battery"), field="has_battery", default=False)
        has_mag = _strict_bool(sub.get("has_magnet"), field="has_magnet", default=False)
        has_rf = _strict_bool(sub.get("has_rf"), field="has_rf", default=False)

        if has_bat and has_mag:
            lane = "special_battery_and_magnet_review"
        elif has_bat:
            lane = "special_battery_air"
        elif has_mag:
            lane = "special_magnet_air"
        elif has_rf:
            lane = "special_rf_compliance_air"
        else:
            lane = "general_air"

        parcels.setdefault(lane, []).append(
            {
                "name": name,
                "supplier": supplier,
                "mass_g": mass_g,
                "hs_code": str(sub.get("hs_code") or "").strip() or None,
                "requires_aruco_qc": _strict_bool(sub.get("requires_aruco_qc"), field="requires_aruco_qc", default=True),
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
                "skip_webhook": True,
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
                "pricing_tier": "OPEN_SOURCE_FREE",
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
                "pricing_tier": "BYOK_FREE_OR_MANAGED",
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
                "pricing_tier": "BYOK_FREE",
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
                "pricing_tier": "H0_FREE_OR_MANAGED_ESCROW",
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
                "default_profile": "cn_consolidation_hub",
                "pricing_tier": "OPEN_STANDARD_OR_MANAGED_HUB",
            },
        ],
    }


def unified_quote(req: dict[str, Any], runtime_dir: pathlib.Path | None = None) -> dict[str, Any]:
    adapter = str(req.get("adapter") or "").strip().lower()
    if adapter == "bambu_local":
        safety = validate_safety_and_compliance(
            title=str(req.get("title") or "Local 3D Print"),
            instructions=str(req.get("notes") or ""),
            category=str(req.get("category") or "general_hardware"),
            voltage_v=req.get("voltage_v", 0.0),
            licensed_electrician_cert=req.get("licensed_electrician_cert", False),
        )
        if not safety["allowed"]:
            raise FabError("SAFETY_POLICY_BLOCKED", "Request rejected by safety/compliance gate.", safety)
        out = bambu_local_dfm_and_quote(req, runtime_dir=runtime_dir)
        out["compliance"] = safety
        return out
    if adapter == "jlc_ecosystem":
        safety = validate_safety_and_compliance(
            title=str(req.get("title") or "JLC Quote"),
            instructions=str(req.get("notes") or ""),
            category=str(req.get("category") or "general_hardware"),
            voltage_v=req.get("voltage_v", 0.0),
            licensed_electrician_cert=req.get("licensed_electrician_cert", False),
            items=req.get("bom") if isinstance(req.get("bom"), list) else None,
        )
        if not safety["allowed"]:
            raise FabError("SAFETY_POLICY_BLOCKED", "Request rejected by safety/compliance gate.", safety)
        out = jlc_dfm_and_quote(req)
        out["compliance"] = safety
        return out
    if adapter == "digikey_mouser":
        return lookup_parts_digikey_mouser(
            req.get("parts") or [],
            provider=str(req.get("provider") or "auto"),
            offline=_strict_bool(req.get("offline"), field="offline", default=False),
        )
    if adapter == "consolidation_hub":
        return plan_consolidation_hub(req, runtime_dir=runtime_dir, emit_hub_qc_wo=False)
    if adapter == "human_wo":
        safety = validate_safety_and_compliance(
            title=str(req.get("title") or "Human Work Order"),
            instructions=str(req.get("instructions") or "Standard inspection"),
            category=str(req.get("category") or "general_hardware"),
            voltage_v=req.get("voltage_v", 0.0),
            licensed_electrician_cert=req.get("licensed_electrician_cert", False),
        )
        if not safety["allowed"]:
            raise FabError("SAFETY_POLICY_BLOCKED", "Human work order rejected by safety/compliance gate.", safety)
        bounty = parse_decimal_money(req.get("bounty", "0.00"), field="bounty")
        currency = str(req.get("currency") or "USD").strip().upper()
        if currency != "USD":
            raise FabError("UNSUPPORTED_CURRENCY", "Only USD is supported until a verified FX table is bound.")
        guard = preview_soul_budget(runtime_dir, cost_usd=bounty)
        return {
            "ok": True,
            "adapter": "human_wo",
            "mode": "HUMAN_WO",
            "executor_tier": str(req.get("executor_tier") or "H0_owner"),
            "currency": currency,
            "estimated_total_usd": fmt_money(bounty),
            "safety": safety,
            "budget_guard_preview": guard,
        }
    raise FabError(
        "UNKNOWN_ADAPTER",
        f"Unknown adapter '{adapter}'. Choose bambu_local, jlc_ecosystem, digikey_mouser, human_wo, or consolidation_hub.",
    )
