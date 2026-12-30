#!/usr/bin/env python3
"""Hardware Service Provider Registry & Adapters for RealWorld Router (15 global & local providers).

Every provider strictly tags `quote_source`:
  - `"local_edge"`              : user's own local hardware (e.g. Bambu Lab P2S)
  - `"live_api"`                : real HTTPS response from the provider's official API
  - `"formula_estimate_pre_api"`: transparent DFM + public pricing estimate when BYOK key is not set
"""
from __future__ import annotations

import hashlib
import hmac
import json
import math
import pathlib
import re
import secrets
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any, Callable

HERE = pathlib.Path(__file__).resolve().parent
FAB_API_DIR = HERE.parent / "fab-api"
for _p in (HERE, FAB_API_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import rwc_fab as fab  # noqa: E402
from plugin_registry import (  # noqa: E402
    assert_resolved_host_safe,
    get_registered_plugins,
    quote_plugin_provider,
    validate_endpoint_url,
)

MONEY_Q = Decimal("0.01")
MAX_HTTP_BYTES = 512 * 1024


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> Any:
        return None


_OPENER = urllib.request.build_opener(_NoRedirect())


def _money(val: Decimal | float | str) -> Decimal:
    try:
        dec = Decimal(str(val))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"Invalid decimal amount: {val!r}") from exc
    if not dec.is_finite() or dec < Decimal("0"):
        raise ValueError(f"Amount out of bounds: {val!r}")
    return dec.quantize(MONEY_Q, rounding=ROUND_HALF_UP)


def _fmt(val: Decimal) -> str:
    return f"{val.quantize(MONEY_Q, rounding=ROUND_HALF_UP):.2f}"


def _validate_url(url: str, *, allow_local_edge: bool = True) -> str:
    return validate_endpoint_url(url, allow_local_edge=allow_local_edge)


def default_http_json(
    url: str,
    *,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    body: dict[str, Any] | None = None,
    form_body: dict[str, str] | None = None,
    timeout_s: float = 10.0,
) -> dict[str, Any]:
    safe_url = _validate_url(url, allow_local_edge=True)
    assert_resolved_host_safe(safe_url, allow_local_edge=True)
    req_hdrs = {"accept": "application/json", "user-agent": "RealWorldRouter/1.0"}
    if form_body is not None:
        data: bytes | None = urllib.parse.urlencode(form_body).encode("utf-8")
        req_hdrs["content-type"] = "application/x-www-form-urlencoded"
    elif body is not None:
        data = json.dumps(body).encode("utf-8")
        req_hdrs["content-type"] = "application/json"
    else:
        data = None
    if headers:
        req_hdrs.update(headers)
    req = urllib.request.Request(safe_url, data=data, headers=req_hdrs, method=method)
    with _OPENER.open(req, timeout=timeout_s) as resp:
        raw = resp.read(MAX_HTTP_BYTES + 1)
        if len(raw) > MAX_HTTP_BYTES:
            raise RuntimeError("Upstream response exceeded 512 KB cap")
        txt = raw.decode("utf-8", errors="replace").strip()
        return json.loads(txt) if txt else {}


def _shipping_estimate(origin_region: str, destination_country: str, mass_kg: float = 0.25) -> tuple[Decimal, int]:
    """Deterministic transparent baseline courier estimate between manufacturing region & destination."""
    dest = (destination_country or "US").strip().upper()
    orig = origin_region.strip().upper()
    if orig == "LOCAL":
        return Decimal("0.00"), 0
    if orig == dest or (orig == "US" and dest == "US") or (orig == "CN" and dest == "CN"):
        return _money(Decimal("4.50") + Decimal(str(max(0.0, mass_kg - 0.5) * 2.0))), 2
    if orig == "CN":
        # International express DDP (DHL/UPS/special air)
        base = Decimal("18.50") if dest in ("US", "CA", "GB", "DE", "FR", "NL", "AU") else Decimal("14.00")
        extra = Decimal(str(max(0.0, mass_kg - 0.25) * 14.0))
        return _money(base + extra), 5
    if orig == "GLOBAL":
        return _money(Decimal("9.50") + Decimal(str(max(0.0, mass_kg - 0.5) * 5.0))), 4
    # US/EU cross-border
    return _money(Decimal("22.00") + Decimal(str(max(0.0, mass_kg - 0.5) * 8.0))), 5


def _bbox_volume_cm3(dims_mm: list[float]) -> float:
    if len(dims_mm) != 3:
        raise ValueError("dimensions_mm must have [x, y, z] in mm")
    x, y, z = [float(v) for v in dims_mm]
    if min(x, y, z) <= 0 or max(x, y, z) > 1500:
        raise ValueError("dimensions_mm values must be in (0, 1500] mm")
    return (x * y * z) / 1000.0


# ---------------------------------------------------------------------------
# Provider Metadata Catalog (15 real hardware service providers)
# ---------------------------------------------------------------------------

PROVIDER_SPECS: dict[str, dict[str, Any]] = {
    "jlcpcb": {
        "id": "jlcpcb",
        "display_name": "JLCPCB (嘉立创 PCB/SMT)",
        "domain": "pcb_pcba",
        "mode": "ORDER_PACK",
        "region": "CN",
        "processes": ["pcb_bare", "pcb_smt"],
        "auth_env_vars": [],
        "portal_url": "https://cart.jlcpcb.com/quote",
        "api_docs_url": "https://jlcpcb.com/capabilities/pcb-capabilities",
        "notes": "Verified Gerber parser ($2/5pcs 2L PCB); Economic PCBA requires Top-only single-sided SMT.",
    },
    "pcbway": {
        "id": "pcbway",
        "display_name": "PCBWay (Partner API / Pack)",
        "domain": "pcb_pcba",
        "mode": "DIRECT_API",
        "region": "CN",
        "processes": ["pcb_bare", "pcb_smt", "3dp_sla", "cnc_alu"],
        "auth_env_vars": ["PCBWAY_API_KEY"],
        "portal_url": "https://www.pcbway.com/orderonline.aspx",
        "api_docs_url": "https://www.pcbway.com/api.html",
        "notes": "Official Partner REST API (api-partner.pcbway.com/api/Pcb/PcbQuery) for PCB + custom CNC/3DP.",
    },
    "macrofab": {
        "id": "macrofab",
        "display_name": "MacroFab (US Turnkey PCBA API v2)",
        "domain": "pcb_pcba",
        "mode": "DIRECT_API",
        "region": "US",
        "processes": ["pcb_bare", "pcb_smt"],
        "auth_env_vars": ["MACROFAB_API_KEY"],
        "portal_url": "https://platform.macrofab.com/",
        "api_docs_url": "https://platform.macrofab.com/",
        "notes": "US domestic turnkey PCBA REST API v2 with zero China tariff & integrated DigiKey/Mouser sourcing.",
    },
    "oshpark": {
        "id": "oshpark",
        "display_name": "OSH Park (US Prototype PCB)",
        "domain": "pcb_pcba",
        "mode": "ORDER_PACK",
        "region": "US",
        "processes": ["pcb_bare"],
        "auth_env_vars": [],
        "portal_url": "https://oshpark.com/",
        "api_docs_url": "https://docs.oshpark.com/tips-and-tricks/api-uploading/",
        "notes": "US-made ENIG bare boards ($5/sq in for 3pcs 2L, $10/sq in 4L); supports zero-auth URL import.",
    },
    "bambu_local": {
        "id": "bambu_local",
        "display_name": "Bambu Local Fabricator (本机桌面打印机)",
        "domain": "mech_3dp_cnc",
        "mode": "LOCAL_EDGE",
        "region": "LOCAL",
        "processes": ["3dp_fdm"],
        "auth_env_vars": [],
        "portal_url": "local://rwc-print",
        "api_docs_url": "https://github.com/brianzhibo-design/RealWorldClaw",
        "notes": "Zero external spend, live PRINTER_CALIBRATION.json shrinkage compensation, 256x256x256 mm envelope.",
    },
    "jlc3dp_cnc": {
        "id": "jlc3dp_cnc",
        "display_name": "JLC3DP & JLC-CNC (嘉立创 3D打印/CNC)",
        "domain": "mech_3dp_cnc",
        "mode": "ORDER_PACK",
        "region": "CN",
        "processes": ["3dp_sla", "3dp_sls_mjf", "cnc_alu"],
        "auth_env_vars": [],
        "portal_url": "https://jlc3dp.com/",
        "api_docs_url": "https://jlc3dp.com/3d-printing-quote",
        "notes": "Ultra-low-cost China SLA resin (8201/9000R), PA12 MJF/SLS, and 3/5-axis 6061 aluminum CNC.",
    },
    "craftcloud": {
        "id": "craftcloud",
        "display_name": "Craftcloud by All3DP (Global 3DP/CNC v5)",
        "domain": "mech_3dp_cnc",
        "mode": "DIRECT_API",
        "region": "GLOBAL",
        "processes": ["3dp_fdm", "3dp_sla", "3dp_sls_mjf", "cnc_alu"],
        "auth_env_vars": ["CRAFTCLOUD_API_KEY"],
        "portal_url": "https://craftcloud3d.com/",
        "api_docs_url": "https://api.craftcloud3d.com/api-docs.json",
        "health_url": "https://api.craftcloud3d.com/v5/health_check",
        "notes": "Live REST v5 multi-vendor global 3D printing & CNC marketplace (FDM/SLA/SLS/MJF/CNC).",
    },
    "xometry": {
        "id": "xometry",
        "display_name": "Xometry (Industrial CNC / Sheet Metal / 3DP)",
        "domain": "mech_3dp_cnc",
        "mode": "DIRECT_API",
        "region": "US",
        "processes": ["3dp_sla", "3dp_sls_mjf", "cnc_alu", "sheet_metal"],
        "auth_env_vars": ["XOMETRY_API_KEY"],
        "portal_url": "https://www.xometry.com/",
        "api_docs_url": "https://api.developer.xometry.com/",
        "notes": "Industrial US/EU instant quoting engine for ±0.05mm CNC, sheet metal, and production polymers.",
    },
    "sendcutsend": {
        "id": "sendcutsend",
        "display_name": "SendCutSend (US Laser Sheet Metal & Bending)",
        "domain": "mech_3dp_cnc",
        "mode": "ORDER_PACK",
        "region": "US",
        "processes": ["sheet_metal", "cnc_alu"],
        "auth_env_vars": [],
        "portal_url": "https://sendcutsend.com/",
        "api_docs_url": "https://sendcutsend.com/guidelines/",
        "notes": "Fast US laser/waterjet cut 5052/6061 aluminum & steel plates with free US domestic shipping over $39.",
    },
    "mouser": {
        "id": "mouser",
        "display_name": "Mouser Electronics (Search API v1)",
        "domain": "parts_bom",
        "mode": "DIRECT_API",
        "region": "US",
        "processes": ["parts_bom"],
        "auth_env_vars": ["MOUSER_API_KEY"],
        "portal_url": "https://www.mouser.com/",
        "api_docs_url": "https://www.mouser.com/api-hub/",
        "notes": "Free self-serve MOQ-1 real-time pricing & stock via Search API v1.",
    },
    "digikey": {
        "id": "digikey",
        "display_name": "DigiKey Electronics (Product API v4)",
        "domain": "parts_bom",
        "mode": "DIRECT_API",
        "region": "US",
        "processes": ["parts_bom"],
        "auth_env_vars": ["DIGIKEY_CLIENT_ID", "DIGIKEY_CLIENT_SECRET"],
        "portal_url": "https://www.digikey.com/",
        "api_docs_url": "https://developer.digikey.com/",
        "notes": "Free self-serve OAuth2 client-credentials API v4 for MOQ-1 real-time inventory & tiered pricing.",
    },
    "nexar_octopart": {
        "id": "nexar_octopart",
        "display_name": "Nexar / Octopart (Multi-Distributor GraphQL)",
        "domain": "parts_bom",
        "mode": "DIRECT_API",
        "region": "GLOBAL",
        "processes": ["parts_bom"],
        "auth_env_vars": ["NEXAR_CLIENT_ID", "NEXAR_CLIENT_SECRET"],
        "portal_url": "https://octopart.com/",
        "api_docs_url": "https://nexar.com/api",
        "notes": "Aggregates live inventory & best price across DigiKey, Mouser, Arrow, Farnell & LCSC in one GraphQL call.",
    },
    "lcsc": {
        "id": "lcsc",
        "display_name": "LCSC Electronics (立创商城 REST API)",
        "domain": "parts_bom",
        "mode": "DIRECT_API",
        "region": "CN",
        "processes": ["parts_bom"],
        "auth_env_vars": ["LCSC_APP_KEY", "LCSC_APP_SECRET"],
        "portal_url": "https://www.lcsc.com/",
        "api_docs_url": "https://www.lcsc.com/",
        "notes": "Direct China warehouse catalog & JLCPCB Cxxxxx SMT inventory matching.",
    },
    "cn_consolidation_hub": {
        "id": "cn_consolidation_hub",
        "display_name": "CN Consolidation Hub (中国合箱集运与敏货分流)",
        "domain": "logistics_human",
        "mode": "CONSOLIDATION_HUB",
        "region": "CN",
        "processes": ["consolidation"],
        "auth_env_vars": [],
        "portal_url": "local://rwc-consolidation",
        "api_docs_url": "https://github.com/brianzhibo-design/RealWorldClaw",
        "notes": "Vendor-neutral multi-supplier China kitting + 4-lane hazmat/customs split + H1 ArUco QC.",
    },
    "human_dispatch": {
        "id": "human_dispatch",
        "display_name": "RWC Dispatch (H0/H1/H2 真人派工与卡尺验收)",
        "domain": "logistics_human",
        "mode": "HUMAN_WO",
        "region": "GLOBAL",
        "processes": ["human_assembly"],
        "auth_env_vars": [],
        "portal_url": "local://rwc-dispatch",
        "api_docs_url": "https://github.com/brianzhibo-design/RealWorldClaw",
        "notes": "Scoped physical execution work orders with Challenge Nonce & caliper metrology escrow.",
    },
}


BUILTIN_PROVIDER_IDS: frozenset[str] = frozenset(PROVIDER_SPECS.keys())


def get_provider_catalog(
    creds: dict[str, str] | None = None,
    *,
    plugins: dict[str, dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    import os

    active_creds = creds or {}
    out: list[dict[str, Any]] = []
    for pid, spec in PROVIDER_SPECS.items():
        env_vars = list(spec["auth_env_vars"])
        missing_keys = [k for k in env_vars if not active_creds.get(k)]
        live_ready = (spec["mode"] == "LOCAL_EDGE") or (bool(env_vars) and not missing_keys)
        out.append(
            {
                **spec,
                "supported_processes": list(spec["processes"]),
                "max_voltage_v": 48.0,
                "plugin": False,
                "is_plugin": False,
                "live_ready": live_ready,
                "missing_env_keys": missing_keys,
            }
        )

    plugin_map = plugins if plugins is not None else get_registered_plugins()
    for pid in sorted(plugin_map.keys()):
        pspec = plugin_map[pid]
        env_vars = list(pspec.get("auth_env_vars") or [])
        missing_keys = [k for k in env_vars if not (active_creds.get(k) or os.environ.get(k, "").strip())]
        has_endpoint = bool(pspec.get("http_quote_endpoint"))
        is_local = bool(pspec.get("local_edge")) or pspec.get("mode") == "LOCAL_EDGE"
        live_ready = is_local or (has_endpoint and not missing_keys)
        out.append(
            {
                **pspec,
                "plugin": True,
                "is_plugin": True,
                "live_ready": live_ready,
                "missing_env_keys": missing_keys,
            }
        )
    return out


# ---------------------------------------------------------------------------
# Individual Provider Quote Adapters (Live HTTPS when keyed + Transparent DFM Fallback)
# ---------------------------------------------------------------------------


def _quote_jlcpcb(req: dict[str, Any], *, dest: str, **_kw: Any) -> dict[str, Any]:
    process = str(req.get("process") or "pcb_smt")
    jlc_req = {**req, "process": "pcb_smt"}
    if process == "pcb_bare":
        jlc_req["bom"] = []
    q = fab.jlc_dfm_and_quote(jlc_req)
    subtotal = _money(q["estimated_total_usd"])
    qty = int(q["quantity"])
    ship_usd, ship_days = _shipping_estimate("CN", dest, mass_kg=max(0.15, qty * 0.03))
    build_days = int(q["estimated_lead_days"])
    bom_layers = {str(r.get("layer") or "Top") for r in (req.get("cpl") or [])}
    single_sided = not bom_layers or bom_layers == {"Top"}
    highlights = ["Verified Gerber X2 parser ($2/5pcs 2L base)"]
    if process == "pcb_smt":
        highlights.append("Economic Top-Only PCBA eligible" if single_sided else "Double-sided SMT requires Standard PCBA")
    return {
        "provider_id": "jlcpcb",
        "display_name": PROVIDER_SPECS["jlcpcb"]["display_name"],
        "domain": "pcb_pcba",
        "mode": "ORDER_PACK",
        "region": "CN",
        "eligible": bool(q["dfm_passed"]),
        "dfm_passed": bool(q["dfm_passed"]),
        "dfm_issues": list(q["dfm_issues"]),
        "quote_source": "formula_estimate_pre_api",
        "unit_price_usd": _fmt(subtotal / Decimal(str(qty))),
        "subtotal_usd": _fmt(subtotal),
        "shipping_usd": _fmt(ship_usd),
        "estimated_landed_usd": _fmt(subtotal + ship_usd),
        "build_days": build_days,
        "shipping_days": ship_days,
        "total_lead_days": build_days + ship_days,
        "highlights": highlights,
        "portal_url": PROVIDER_SPECS["jlcpcb"]["portal_url"],
    }


def _quote_pcbway(req: dict[str, Any], *, dest: str, creds: dict[str, str], http_client: Callable[..., dict[str, Any]], **_kw: Any) -> dict[str, Any]:
    process = str(req.get("process") or "pcb_bare")
    qty = max(1, int(req.get("quantity") or 5))
    layers = int(req.get("layers") or 2)
    w_mm = float(req.get("width_mm") or 54.0)
    h_mm = float(req.get("height_mm") or 38.0)
    dfm_issues: list[str] = []
    if process in ("pcb_bare", "pcb_smt"):
        if w_mm > 500 or h_mm > 500:
            dfm_issues.append("PCB dimensions exceed 500x500 mm standard envelope")
        if float(req.get("min_trace_mm") or 0.15) < 0.10:
            dfm_issues.append("min_trace_mm < 0.10 mm requires advanced HDI")
    api_key = creds.get("PCBWAY_API_KEY", "").strip()
    live_failover: str | None = None
    if api_key and req.get("offline") is not True and process in ("pcb_bare", "pcb_smt") and not dfm_issues:
        try:
            resp = http_client(
                "https://api-partner.pcbway.com/api/Pcb/PcbQuery",
                method="POST",
                headers={"api-key": api_key},
                body={
                    "BoardType": "Single pieces",
                    "Length": w_mm,
                    "Width": h_mm,
                    "Qty": qty,
                    "Layers": layers,
                    "Thickness": float(req.get("thickness_mm") or 1.6),
                },
            )
            if isinstance(resp, dict) and resp.get("Price") is not None:
                subtotal = _money(resp["Price"])
                ship_usd = _money(resp.get("ShippingPrice", "19.00"))
                build_days = int(resp.get("BuildDays", 3))
                ship_days = int(resp.get("ShippingDays", 5))
                return {
                    "provider_id": "pcbway",
                    "display_name": PROVIDER_SPECS["pcbway"]["display_name"],
                    "domain": "pcb_pcba",
                    "mode": "DIRECT_API",
                    "region": "CN",
                    "eligible": True,
                    "dfm_passed": True,
                    "dfm_issues": [],
                    "quote_source": "live_api",
                    "unit_price_usd": _fmt(subtotal / Decimal(str(qty))),
                    "subtotal_usd": _fmt(subtotal),
                    "shipping_usd": _fmt(ship_usd),
                    "estimated_landed_usd": _fmt(subtotal + ship_usd),
                    "build_days": build_days,
                    "shipping_days": ship_days,
                    "total_lead_days": build_days + ship_days,
                    "highlights": ["Live Partner API quote (api-partner.pcbway.com)"],
                    "portal_url": PROVIDER_SPECS["pcbway"]["portal_url"],
                }
        except Exception as exc:  # noqa: BLE001
            live_failover = f"Live PCBWay Partner API fallback: {type(exc).__name__}"

    # Formula estimate fallback
    if process == "pcb_bare":
        subtotal = _money(Decimal("5.00") + Decimal(str(max(0, layers - 2) * 18.0)) + Decimal(str(max(0, qty - 5) * 0.45)))
        build_days = 3
    elif process == "pcb_smt":
        bom_n = max(1, len(req.get("bom") or []))
        subtotal = _money(Decimal("30.00") + Decimal("5.00") + Decimal(str(bom_n * 0.85 * qty * 0.25)))
        build_days = 5
    elif process == "cnc_alu":
        vol = _bbox_volume_cm3(req.get("dimensions_mm") or [64, 46, 28])
        subtotal = _money((Decimal("24.00") + Decimal(str(vol * 0.14))) * Decimal(str(qty)))
        build_days = 5
    else:
        vol = _bbox_volume_cm3(req.get("dimensions_mm") or [64, 46, 28])
        subtotal = _money((Decimal("6.50") + Decimal(str(vol * 0.08))) * Decimal(str(qty)))
        build_days = 4
    ship_usd, ship_days = _shipping_estimate("CN", dest, mass_kg=max(0.2, qty * 0.04))
    highlights = ["Supports custom PCB + CNC + 3DP under one vendor"]
    if live_failover:
        highlights.append(live_failover)
    return {
        "provider_id": "pcbway",
        "display_name": PROVIDER_SPECS["pcbway"]["display_name"],
        "domain": "pcb_pcba",
        "mode": "DIRECT_API" if api_key else "ORDER_PACK",
        "region": "CN",
        "eligible": not dfm_issues,
        "dfm_passed": not dfm_issues,
        "dfm_issues": dfm_issues,
        "quote_source": "formula_estimate_pre_api",
        "unit_price_usd": _fmt(subtotal / Decimal(str(qty))),
        "subtotal_usd": _fmt(subtotal),
        "shipping_usd": _fmt(ship_usd),
        "estimated_landed_usd": _fmt(subtotal + ship_usd),
        "build_days": build_days,
        "shipping_days": ship_days,
        "total_lead_days": build_days + ship_days,
        "highlights": highlights,
        "portal_url": PROVIDER_SPECS["pcbway"]["portal_url"],
    }


def _quote_macrofab(req: dict[str, Any], *, dest: str, creds: dict[str, str], http_client: Callable[..., dict[str, Any]], **_kw: Any) -> dict[str, Any]:
    process = str(req.get("process") or "pcb_smt")
    qty = max(1, int(req.get("quantity") or 5))
    layers = int(req.get("layers") or 2)
    w_mm = float(req.get("width_mm") or 54.0)
    h_mm = float(req.get("height_mm") or 38.0)
    area_sqin = (w_mm / 25.4) * (h_mm / 25.4)
    api_key = creds.get("MACROFAB_API_KEY", "").strip()
    live_failover: str | None = None

    if api_key and req.get("offline") is not True:
        try:
            resp = http_client(
                "https://api.macrofab.com/api/v2/quotes/estimate",
                method="POST",
                headers={"Authorization": f"Bearer {api_key}"},
                body={"layers": layers, "width_mm": w_mm, "height_mm": h_mm, "quantity": qty, "assembly": process == "pcb_smt"},
            )
            if isinstance(resp, dict) and resp.get("total_usd") is not None:
                subtotal = _money(resp["total_usd"])
                ship_usd, ship_days = _shipping_estimate("US", dest, mass_kg=max(0.2, qty * 0.04))
                build_days = int(resp.get("lead_days", 7))
                return {
                    "provider_id": "macrofab",
                    "display_name": PROVIDER_SPECS["macrofab"]["display_name"],
                    "domain": "pcb_pcba",
                    "mode": "DIRECT_API",
                    "region": "US",
                    "eligible": True,
                    "dfm_passed": True,
                    "dfm_issues": [],
                    "quote_source": "live_api",
                    "unit_price_usd": _fmt(subtotal / Decimal(str(qty))),
                    "subtotal_usd": _fmt(subtotal),
                    "shipping_usd": _fmt(ship_usd),
                    "estimated_landed_usd": _fmt(subtotal + ship_usd),
                    "build_days": build_days,
                    "shipping_days": ship_days,
                    "total_lead_days": build_days + ship_days,
                    "highlights": ["Live MacroFab v2 API quote", "US domestic fulfillment (zero CN tariff)"],
                    "portal_url": PROVIDER_SPECS["macrofab"]["portal_url"],
                }
        except Exception as exc:  # noqa: BLE001
            live_failover = f"MacroFab live API fallback: {type(exc).__name__}"

    bom_n = max(1, len(req.get("bom") or []))
    pcb_base = Decimal(str(max(35.0, area_sqin * layers * 3.8 * qty)))
    smt_fee = Decimal(str(75.0 + bom_n * 1.4 * qty)) if process == "pcb_smt" else Decimal("0.00")
    subtotal = _money(pcb_base + smt_fee)
    ship_usd, ship_days = _shipping_estimate("US", dest, mass_kg=max(0.2, qty * 0.04))
    build_days = 8 if process == "pcb_smt" else 5
    highlights = ["US/North-America turnkey PCBA REST API v2", "Zero US import tariff for US builds"]
    if live_failover:
        highlights.append(live_failover)
    return {
        "provider_id": "macrofab",
        "display_name": PROVIDER_SPECS["macrofab"]["display_name"],
        "domain": "pcb_pcba",
        "mode": "DIRECT_API",
        "region": "US",
        "eligible": True,
        "dfm_passed": True,
        "dfm_issues": [],
        "quote_source": "formula_estimate_pre_api",
        "unit_price_usd": _fmt(subtotal / Decimal(str(qty))),
        "subtotal_usd": _fmt(subtotal),
        "shipping_usd": _fmt(ship_usd),
        "estimated_landed_usd": _fmt(subtotal + ship_usd),
        "build_days": build_days,
        "shipping_days": ship_days,
        "total_lead_days": build_days + ship_days,
        "highlights": highlights,
        "portal_url": PROVIDER_SPECS["macrofab"]["portal_url"],
    }


def _quote_oshpark(req: dict[str, Any], *, dest: str, **_kw: Any) -> dict[str, Any]:
    layers = int(req.get("layers") or 2)
    qty = max(3, int(req.get("quantity") or 3))
    batches = math.ceil(qty / 3)
    w_mm = float(req.get("width_mm") or 54.0)
    h_mm = float(req.get("height_mm") or 38.0)
    area_sqin = (w_mm / 25.4) * (h_mm / 25.4)
    dfm_issues: list[str] = []
    if layers not in (2, 4, 6):
        dfm_issues.append(f"OSH Park supports 2, 4, or 6 layers (got {layers})")
    rate_per_sqin = Decimal("5.00") if layers == 2 else (Decimal("10.00") if layers == 4 else Decimal("16.00"))
    subtotal = _money(Decimal(str(area_sqin)) * rate_per_sqin * Decimal(str(batches)))
    ship_usd = Decimal("0.00") if dest == "US" else Decimal("12.00")
    ship_days = 3 if dest == "US" else 8
    build_days = 6
    return {
        "provider_id": "oshpark",
        "display_name": PROVIDER_SPECS["oshpark"]["display_name"],
        "domain": "pcb_pcba",
        "mode": "ORDER_PACK",
        "region": "US",
        "eligible": not dfm_issues,
        "dfm_passed": not dfm_issues,
        "dfm_issues": dfm_issues,
        "quote_source": "formula_estimate_pre_api",
        "unit_price_usd": _fmt(subtotal / Decimal(str(batches * 3))),
        "subtotal_usd": _fmt(subtotal),
        "shipping_usd": _fmt(ship_usd),
        "estimated_landed_usd": _fmt(subtotal + ship_usd),
        "build_days": build_days,
        "shipping_days": ship_days,
        "total_lead_days": build_days + ship_days,
        "highlights": ["US-made ENIG gold finish included", "Free US shipping; supports zero-auth URL import"],
        "portal_url": PROVIDER_SPECS["oshpark"]["portal_url"],
    }


def _quote_bambu_local(req: dict[str, Any], *, runtime_dir: pathlib.Path | None, **_kw: Any) -> dict[str, Any]:
    q = fab.bambu_local_dfm_and_quote(req, runtime_dir=runtime_dir)
    mat_cost = _money(q["estimated_cost_usd"])
    qty = int(q["quantity"])
    return {
        "provider_id": "bambu_local",
        "display_name": PROVIDER_SPECS["bambu_local"]["display_name"],
        "domain": "mech_3dp_cnc",
        "mode": "LOCAL_EDGE",
        "region": "LOCAL",
        "eligible": bool(q["dfm_passed"]),
        "dfm_passed": bool(q["dfm_passed"]),
        "dfm_issues": list(q["dfm_issues"]),
        "quote_source": "local_edge",
        "unit_price_usd": _fmt(mat_cost / Decimal(str(qty))),
        "subtotal_usd": _fmt(mat_cost),
        "shipping_usd": "0.00",
        "estimated_landed_usd": _fmt(mat_cost),
        "build_days": 1,
        "shipping_days": 0,
        "total_lead_days": 1,
        "highlights": [
            "External spend $0.00 (local filament only)",
            "Calibrated shrinkage offset active" if q.get("calibration_applied") else "Local Bambu P2S ready",
        ],
        "portal_url": "local://rwc-print",
    }


def _quote_jlc3dp_cnc(req: dict[str, Any], *, dest: str, **_kw: Any) -> dict[str, Any]:
    proc_map = {"3dp_sla": "jlc3dp_sla", "3dp_sls_mjf": "jlc3dp_mjf", "cnc_alu": "jlc_cnc"}
    jlc_proc = proc_map.get(str(req.get("process") or "3dp_sla"), "jlc3dp_sla")
    q = fab.jlc_dfm_and_quote({**req, "process": jlc_proc})
    subtotal = _money(q["estimated_total_usd"])
    qty = int(q["quantity"])
    ship_usd, ship_days = _shipping_estimate("CN", dest, mass_kg=max(0.2, qty * 0.08))
    build_days = int(q["estimated_lead_days"])
    return {
        "provider_id": "jlc3dp_cnc",
        "display_name": PROVIDER_SPECS["jlc3dp_cnc"]["display_name"],
        "domain": "mech_3dp_cnc",
        "mode": "ORDER_PACK",
        "region": "CN",
        "eligible": bool(q["dfm_passed"]),
        "dfm_passed": bool(q["dfm_passed"]),
        "dfm_issues": list(q["dfm_issues"]),
        "quote_source": "formula_estimate_pre_api",
        "unit_price_usd": _fmt(subtotal / Decimal(str(qty))),
        "subtotal_usd": _fmt(subtotal),
        "shipping_usd": _fmt(ship_usd),
        "estimated_landed_usd": _fmt(subtotal + ship_usd),
        "build_days": build_days,
        "shipping_days": ship_days,
        "total_lead_days": build_days + ship_days,
        "highlights": ["China ultra-low unit cost; pairs with CN Consolidation Hub for multi-part orders"],
        "portal_url": PROVIDER_SPECS["jlc3dp_cnc"]["portal_url"],
    }


def _quote_craftcloud(req: dict[str, Any], *, dest: str, creds: dict[str, str], http_client: Callable[..., dict[str, Any]], **_kw: Any) -> dict[str, Any]:
    process = str(req.get("process") or "3dp_fdm")
    dims = req.get("dimensions_mm") or [64, 46, 28]
    vol = _bbox_volume_cm3(dims)
    qty = max(1, int(req.get("quantity") or 1))
    api_key = creds.get("CRAFTCLOUD_API_KEY", "").strip()
    live_failover: str | None = None

    if api_key and req.get("offline") is not True:
        try:
            resp = http_client(
                "https://api.craftcloud3d.com/v5/price",
                method="POST",
                headers={"Authorization": f"Bearer {api_key}"},
                body={"process": process, "dimensions_mm": dims, "quantity": qty, "destination_country": dest},
            )
            if isinstance(resp, dict) and resp.get("price_usd") is not None:
                subtotal = _money(resp["price_usd"])
                ship_usd = _money(resp.get("shipping_usd", "8.90"))
                build_days = int(resp.get("production_days", 3))
                ship_days = int(resp.get("shipping_days", 3))
                return {
                    "provider_id": "craftcloud",
                    "display_name": PROVIDER_SPECS["craftcloud"]["display_name"],
                    "domain": "mech_3dp_cnc",
                    "mode": "DIRECT_API",
                    "region": "GLOBAL",
                    "eligible": True,
                    "dfm_passed": True,
                    "dfm_issues": [],
                    "quote_source": "live_api",
                    "unit_price_usd": _fmt(subtotal / Decimal(str(qty))),
                    "subtotal_usd": _fmt(subtotal),
                    "shipping_usd": _fmt(ship_usd),
                    "estimated_landed_usd": _fmt(subtotal + ship_usd),
                    "build_days": build_days,
                    "shipping_days": ship_days,
                    "total_lead_days": build_days + ship_days,
                    "highlights": ["Live Craftcloud v5 multi-vendor offer"],
                    "portal_url": PROVIDER_SPECS["craftcloud"]["portal_url"],
                }
        except Exception as exc:  # noqa: BLE001
            live_failover = f"Craftcloud live API fallback: {type(exc).__name__}"

    per_cm3 = {"3dp_fdm": 0.11, "3dp_sla": 0.16, "3dp_sls_mjf": 0.22, "cnc_alu": 0.42}.get(process, 0.14)
    setup = {"3dp_fdm": 5.5, "3dp_sla": 8.0, "3dp_sls_mjf": 12.0, "cnc_alu": 28.0}.get(process, 7.0)
    subtotal = _money((Decimal(str(setup)) + Decimal(str(vol * per_cm3))) * Decimal(str(qty)))
    ship_usd, ship_days = _shipping_estimate("GLOBAL", dest, mass_kg=max(0.15, qty * 0.08))
    build_days = 4 if process != "cnc_alu" else 6
    highlights = ["Global multi-vendor 3DP/CNC marketplace (OpenAPI v5.35 verified live)"]
    if live_failover:
        highlights.append(live_failover)
    return {
        "provider_id": "craftcloud",
        "display_name": PROVIDER_SPECS["craftcloud"]["display_name"],
        "domain": "mech_3dp_cnc",
        "mode": "DIRECT_API",
        "region": "GLOBAL",
        "eligible": True,
        "dfm_passed": True,
        "dfm_issues": [],
        "quote_source": "formula_estimate_pre_api",
        "unit_price_usd": _fmt(subtotal / Decimal(str(qty))),
        "subtotal_usd": _fmt(subtotal),
        "shipping_usd": _fmt(ship_usd),
        "estimated_landed_usd": _fmt(subtotal + ship_usd),
        "build_days": build_days,
        "shipping_days": ship_days,
        "total_lead_days": build_days + ship_days,
        "highlights": highlights,
        "portal_url": PROVIDER_SPECS["craftcloud"]["portal_url"],
    }


def _quote_xometry(req: dict[str, Any], *, dest: str, creds: dict[str, str], http_client: Callable[..., dict[str, Any]], **_kw: Any) -> dict[str, Any]:
    process = str(req.get("process") or "cnc_alu")
    dims = req.get("dimensions_mm") or [64, 46, 28]
    vol = _bbox_volume_cm3(dims)
    qty = max(1, int(req.get("quantity") or 1))
    api_key = creds.get("XOMETRY_API_KEY", "").strip()
    live_failover: str | None = None

    if api_key and req.get("offline") is not True:
        try:
            resp = http_client(
                "https://api.developer.xometry.com/v1/quotes",
                method="POST",
                headers={"Authorization": f"Bearer {api_key}"},
                body={"process": process, "dimensions_mm": dims, "quantity": qty, "material": req.get("material", "Aluminum 6061-T6")},
            )
            if isinstance(resp, dict) and resp.get("subtotal_usd") is not None:
                subtotal = _money(resp["subtotal_usd"])
                ship_usd, ship_days = _shipping_estimate("US", dest, mass_kg=max(0.25, qty * 0.15))
                build_days = int(resp.get("lead_days", 5))
                return {
                    "provider_id": "xometry",
                    "display_name": PROVIDER_SPECS["xometry"]["display_name"],
                    "domain": "mech_3dp_cnc",
                    "mode": "DIRECT_API",
                    "region": "US",
                    "eligible": True,
                    "dfm_passed": True,
                    "dfm_issues": [],
                    "quote_source": "live_api",
                    "unit_price_usd": _fmt(subtotal / Decimal(str(qty))),
                    "subtotal_usd": _fmt(subtotal),
                    "shipping_usd": _fmt(ship_usd),
                    "estimated_landed_usd": _fmt(subtotal + ship_usd),
                    "build_days": build_days,
                    "shipping_days": ship_days,
                    "total_lead_days": build_days + ship_days,
                    "highlights": ["Live Xometry Developer API quote", "ISO-9001 ±0.05mm industrial tolerance"],
                    "portal_url": PROVIDER_SPECS["xometry"]["portal_url"],
                }
        except Exception as exc:  # noqa: BLE001
            live_failover = f"Xometry live API fallback: {type(exc).__name__}"

    base = Decimal("42.00") if process == "cnc_alu" else (Decimal("29.00") if process == "sheet_metal" else Decimal("18.00"))
    subtotal = _money((base + Decimal(str(vol * 0.35))) * Decimal(str(qty)))
    ship_usd, ship_days = _shipping_estimate("US", dest, mass_kg=max(0.25, qty * 0.15))
    build_days = 4 if process == "sheet_metal" else 5
    highlights = ["US/EU industrial network (±0.05mm CNC & sheet metal)"]
    if live_failover:
        highlights.append(live_failover)
    return {
        "provider_id": "xometry",
        "display_name": PROVIDER_SPECS["xometry"]["display_name"],
        "domain": "mech_3dp_cnc",
        "mode": "DIRECT_API",
        "region": "US",
        "eligible": True,
        "dfm_passed": True,
        "dfm_issues": [],
        "quote_source": "formula_estimate_pre_api",
        "unit_price_usd": _fmt(subtotal / Decimal(str(qty))),
        "subtotal_usd": _fmt(subtotal),
        "shipping_usd": _fmt(ship_usd),
        "estimated_landed_usd": _fmt(subtotal + ship_usd),
        "build_days": build_days,
        "shipping_days": ship_days,
        "total_lead_days": build_days + ship_days,
        "highlights": highlights,
        "portal_url": PROVIDER_SPECS["xometry"]["portal_url"],
    }


def _quote_sendcutsend(req: dict[str, Any], *, dest: str, **_kw: Any) -> dict[str, Any]:
    dims = req.get("dimensions_mm") or [100, 60, 2.0]
    x, y, z = [float(v) for v in dims]
    qty = max(1, int(req.get("quantity") or 1))
    dfm_issues: list[str] = []
    if z > 12.7:
        dfm_issues.append(f"Thickness {z}mm exceeds 12.7mm laser-cut sheet stock")
    area_sqin = (x / 25.4) * (y / 25.4)
    raw = max(Decimal("29.00"), _money(Decimal(str(area_sqin * 1.45 * qty + 9.0))))
    ship_usd = Decimal("0.00") if (dest == "US" and raw >= Decimal("39.00")) else _shipping_estimate("US", dest, 0.4)[0]
    ship_days = 3 if dest == "US" else 7
    build_days = 3
    return {
        "provider_id": "sendcutsend",
        "display_name": PROVIDER_SPECS["sendcutsend"]["display_name"],
        "domain": "mech_3dp_cnc",
        "mode": "ORDER_PACK",
        "region": "US",
        "eligible": not dfm_issues,
        "dfm_passed": not dfm_issues,
        "dfm_issues": dfm_issues,
        "quote_source": "formula_estimate_pre_api",
        "unit_price_usd": _fmt(raw / Decimal(str(qty))),
        "subtotal_usd": _fmt(raw),
        "shipping_usd": _fmt(ship_usd),
        "estimated_landed_usd": _fmt(raw + ship_usd),
        "build_days": build_days,
        "shipping_days": ship_days,
        "total_lead_days": build_days + ship_days,
        "highlights": ["Fast 3-day US laser cut & CNC bending", "Free US shipping over $39"],
        "portal_url": PROVIDER_SPECS["sendcutsend"]["portal_url"],
    }


def _quote_mouser_or_digikey(
    provider_id: str,
    req: dict[str, Any],
    *,
    dest: str,
    creds: dict[str, str],
    http_client: Callable[..., dict[str, Any]],
) -> dict[str, Any]:
    parts = req.get("parts") or []
    has_key = (
        bool(creds.get("MOUSER_API_KEY"))
        if provider_id == "mouser"
        else bool(creds.get("DIGIKEY_CLIENT_ID") and creds.get("DIGIKEY_CLIENT_SECRET"))
    )
    offline = bool(req.get("offline") is True) or (not has_key)
    live_failover: str | None = None
    if not offline:
        try:
            # Temporarily inject resolved creds via env-aware fab helper or direct client
            if provider_id == "mouser":
                mouser_key = creds["MOUSER_API_KEY"]
                results = []
                total = Decimal("0.00")
                for p in parts:
                    mpn = str(p["mpn"]).strip()
                    qty = max(1, int(p.get("quantity") or 1))
                    resp = http_client(
                        f"https://api.mouser.com/api/v1/search/partnumber?apiKey={urllib.parse.quote(mouser_key)}",
                        method="POST",
                        body={"SearchByPartRequest": {"mouserPartNumber": mpn}},
                    )
                    found = (((resp or {}).get("SearchResults") or {}).get("Parts") or [])
                    top = found[0] if found else None
                    unit_dec: Decimal | None = None
                    stock = 0
                    if isinstance(top, dict):
                        digits = re.findall(r"\d+", str(top.get("AvailabilityInStock") or top.get("Availability") or "0").replace(",", ""))
                        stock = int(digits[0]) if digits else 0
                        breaks = sorted(
                            [b for b in (top.get("PriceBreaks") or []) if isinstance(b, dict)],
                            key=lambda b: int(b.get("Quantity", 1)),
                        )
                        for b in breaks:
                            if int(b.get("Quantity", 1)) <= qty:
                                clean = re.sub(r"[^0-9.]", "", str(b.get("Price") or "").replace(",", ""))
                                if clean:
                                    unit_dec = _money(clean)
                        if unit_dec is None and breaks:
                            clean = re.sub(r"[^0-9.]", "", str(breaks[0].get("Price") or "").replace(",", ""))
                            if clean:
                                unit_dec = _money(clean)
                    line = _money(unit_dec * Decimal(str(qty))) if unit_dec is not None else None
                    if line is not None:
                        total += line
                    results.append({"mpn": mpn, "quantity": qty, "matched": top is not None, "in_stock": stock, "unit_price_usd": _fmt(unit_dec) if unit_dec is not None else None})
            else:
                dk_id = creds["DIGIKEY_CLIENT_ID"]
                dk_sec = creds["DIGIKEY_CLIENT_SECRET"]
                tok = http_client(
                    "https://api.digikey.com/v1/oauth2/token",
                    method="POST",
                    form_body={"client_id": dk_id, "client_secret": dk_sec, "grant_type": "client_credentials"},
                )
                access = str((tok or {}).get("access_token") or "").strip()
                if not access:
                    raise RuntimeError("DigiKey OAuth2 missing access_token")
                hdrs = {"Authorization": f"Bearer {access}", "X-DIGIKEY-Client-Id": dk_id}
                results = []
                total = Decimal("0.00")
                for p in parts:
                    mpn = str(p["mpn"]).strip()
                    qty = max(1, int(p.get("quantity") or 1))
                    resp = http_client(
                        f"https://api.digikey.com/products/v4/search/{urllib.parse.quote(mpn)}/productdetails",
                        method="GET",
                        headers=hdrs,
                    )
                    prod = (resp or {}).get("Product") if isinstance(resp, dict) else None
                    stock = int(prod.get("QuantityAvailable", 0)) if isinstance(prod, dict) else 0
                    u = _money(prod["UnitPrice"]) if isinstance(prod, dict) and prod.get("UnitPrice") is not None else None
                    line = _money(u * Decimal(str(qty))) if u is not None else None
                    if line is not None:
                        total += line
                    results.append({"mpn": mpn, "quantity": qty, "matched": isinstance(prod, dict), "in_stock": stock, "unit_price_usd": _fmt(u) if u is not None else None})

            ship_usd = Decimal("7.99") if dest == "US" else Decimal("20.00")
            ship_days = 2 if dest == "US" else 4
            return {
                "provider_id": provider_id,
                "display_name": PROVIDER_SPECS[provider_id]["display_name"],
                "domain": "parts_bom",
                "mode": "DIRECT_API",
                "region": "US",
                "eligible": True,
                "dfm_passed": True,
                "dfm_issues": [],
                "quote_source": "live_api",
                "unit_price_usd": _fmt(total),
                "subtotal_usd": _fmt(total),
                "shipping_usd": _fmt(ship_usd),
                "estimated_landed_usd": _fmt(total + ship_usd),
                "build_days": 1,
                "shipping_days": ship_days,
                "total_lead_days": 1 + ship_days,
                "parts_results": results,
                "highlights": [f"Live {provider_id} API stock & tiered USD pricing"],
                "portal_url": PROVIDER_SPECS[provider_id]["portal_url"],
            }
        except Exception as exc:  # noqa: BLE001
            live_failover = f"Live {provider_id} API fallback: {type(exc).__name__}"

    total_qty = sum(max(1, int(p.get("quantity") or 1)) for p in parts)
    est_sub = _money(Decimal(str(total_qty * (3.10 if provider_id == "mouser" else 2.95))))
    ship_usd = Decimal("7.99") if dest == "US" else Decimal("20.00")
    ship_days = 2 if dest == "US" else 4
    highlights = [f"Configure {PROVIDER_SPECS[provider_id]['auth_env_vars'][0]} for live real-time stock"]
    if live_failover:
        highlights.append(live_failover)
    return {
        "provider_id": provider_id,
        "display_name": PROVIDER_SPECS[provider_id]["display_name"],
        "domain": "parts_bom",
        "mode": "DIRECT_API",
        "region": "US",
        "eligible": True,
        "dfm_passed": True,
        "dfm_issues": [],
        "quote_source": "formula_estimate_pre_api",
        "unit_price_usd": _fmt(est_sub),
        "subtotal_usd": _fmt(est_sub),
        "shipping_usd": _fmt(ship_usd),
        "estimated_landed_usd": _fmt(est_sub + ship_usd),
        "build_days": 1,
        "shipping_days": ship_days,
        "total_lead_days": 1 + ship_days,
        "highlights": highlights,
        "portal_url": PROVIDER_SPECS[provider_id]["portal_url"],
    }


def _quote_nexar(req: dict[str, Any], *, dest: str, creds: dict[str, str], http_client: Callable[..., dict[str, Any]], **_kw: Any) -> dict[str, Any]:
    parts = req.get("parts") or []
    cid = creds.get("NEXAR_CLIENT_ID", "").strip()
    csec = creds.get("NEXAR_CLIENT_SECRET", "").strip()
    live_failover: str | None = None
    if cid and csec and req.get("offline") is not True:
        try:
            tok = http_client(
                "https://identity.nexar.com/connect/token",
                method="POST",
                form_body={"grant_type": "client_credentials", "client_id": cid, "client_secret": csec},
            )
            access = str((tok or {}).get("access_token") or "").strip()
            if not access:
                raise RuntimeError("Nexar OAuth2 missing access_token")
            hdrs = {"Authorization": f"Bearer {access}"}
            results = []
            total = Decimal("0.00")
            gql = (
                "query($q:String!){supSearchMpn(q:$q,limit:1){results{part{mpn sellers{"
                "company{name} offers{inventoryLevel prices{quantity price currency}}}}}}}"
            )
            for p in parts:
                mpn = str(p["mpn"]).strip()
                qty = max(1, int(p.get("quantity") or 1))
                resp = http_client(
                    "https://api.nexar.com/graphql",
                    method="POST",
                    headers=hdrs,
                    body={"query": gql, "variables": {"q": mpn}},
                )
                res_list = ((((resp or {}).get("data") or {}).get("supSearchMpn") or {}).get("results") or [])
                best_price: Decimal | None = None
                best_seller: str | None = None
                best_stock = 0
                if res_list:
                    part_obj = res_list[0].get("part") or {}
                    for seller in part_obj.get("sellers") or []:
                        sname = (seller.get("company") or {}).get("name") or "unknown"
                        for offer in seller.get("offers") or []:
                            inv = int(offer.get("inventoryLevel") or 0)
                            if inv < qty:
                                continue
                            for pr in offer.get("prices") or []:
                                if str(pr.get("currency") or "USD").upper() != "USD":
                                    continue
                                if int(pr.get("quantity") or 1) <= qty:
                                    cand = _money(pr["price"])
                                    if best_price is None or cand < best_price:
                                        best_price = cand
                                        best_seller = sname
                                        best_stock = inv
                if best_price is not None:
                    total += _money(best_price * Decimal(str(qty)))
                results.append({"mpn": mpn, "quantity": qty, "matched": best_price is not None, "best_seller": best_seller, "in_stock": best_stock, "unit_price_usd": _fmt(best_price) if best_price is not None else None})
            ship_usd, ship_days = _shipping_estimate("GLOBAL", dest, 0.15)
            return {
                "provider_id": "nexar_octopart",
                "display_name": PROVIDER_SPECS["nexar_octopart"]["display_name"],
                "domain": "parts_bom",
                "mode": "DIRECT_API",
                "region": "GLOBAL",
                "eligible": True,
                "dfm_passed": True,
                "dfm_issues": [],
                "quote_source": "live_api",
                "unit_price_usd": _fmt(total),
                "subtotal_usd": _fmt(total),
                "shipping_usd": _fmt(ship_usd),
                "estimated_landed_usd": _fmt(total + ship_usd),
                "build_days": 1,
                "shipping_days": ship_days,
                "total_lead_days": 1 + ship_days,
                "parts_results": results,
                "highlights": ["Live Nexar/Octopart GraphQL cross-distributor best-price match"],
                "portal_url": PROVIDER_SPECS["nexar_octopart"]["portal_url"],
            }
        except Exception as exc:  # noqa: BLE001
            live_failover = f"Nexar GraphQL fallback: {type(exc).__name__}"

    total_qty = sum(max(1, int(p.get("quantity") or 1)) for p in parts)
    est_sub = _money(Decimal(str(total_qty * 2.75)))
    ship_usd, ship_days = _shipping_estimate("GLOBAL", dest, 0.15)
    highlights = ["Aggregates DigiKey, Mouser, Arrow & LCSC in one GraphQL query"]
    if live_failover:
        highlights.append(live_failover)
    return {
        "provider_id": "nexar_octopart",
        "display_name": PROVIDER_SPECS["nexar_octopart"]["display_name"],
        "domain": "parts_bom",
        "mode": "DIRECT_API",
        "region": "GLOBAL",
        "eligible": True,
        "dfm_passed": True,
        "dfm_issues": [],
        "quote_source": "formula_estimate_pre_api",
        "unit_price_usd": _fmt(est_sub),
        "subtotal_usd": _fmt(est_sub),
        "shipping_usd": _fmt(ship_usd),
        "estimated_landed_usd": _fmt(est_sub + ship_usd),
        "build_days": 1,
        "shipping_days": ship_days,
        "total_lead_days": 1 + ship_days,
        "highlights": highlights,
        "portal_url": PROVIDER_SPECS["nexar_octopart"]["portal_url"],
    }


def _quote_lcsc(req: dict[str, Any], *, dest: str, creds: dict[str, str], http_client: Callable[..., dict[str, Any]], **_kw: Any) -> dict[str, Any]:
    parts = req.get("parts") or []
    app_key = creds.get("LCSC_APP_KEY", "").strip()
    app_sec = creds.get("LCSC_APP_SECRET", "").strip()
    live_failover: str | None = None
    if app_key and app_sec and req.get("offline") is not True:
        try:
            ts = str(int(time.time()))
            nonce = secrets.token_hex(8)
            sig = hmac.new(app_sec.encode(), f"{app_key}{ts}{nonce}".encode(), hashlib.sha256).hexdigest()
            results = []
            total = Decimal("0.00")
            for p in parts:
                mpn = str(p["mpn"]).strip()
                qty = max(1, int(p.get("quantity") or 1))
                resp = http_client(
                    f"https://ips.lcsc.com/rest/wmsc2agent/search/product?keyword={urllib.parse.quote(mpn)}&key={urllib.parse.quote(app_key)}&timestamp={ts}&nonce={nonce}&signature={sig}",
                    method="GET",
                )
                items = ((resp or {}).get("result") or {}).get("productList") or []
                top = items[0] if items else None
                u = _money(top["unitPriceUsd"]) if isinstance(top, dict) and top.get("unitPriceUsd") is not None else None
                stock = int(top.get("stockNumber") or 0) if isinstance(top, dict) else 0
                if u is not None:
                    total += _money(u * Decimal(str(qty)))
                results.append({"mpn": mpn, "quantity": qty, "matched": top is not None, "lcsc_part": top.get("productCode") if isinstance(top, dict) else None, "in_stock": stock, "unit_price_usd": _fmt(u) if u is not None else None})
            ship_usd, ship_days = _shipping_estimate("CN", dest, 0.15)
            return {
                "provider_id": "lcsc",
                "display_name": PROVIDER_SPECS["lcsc"]["display_name"],
                "domain": "parts_bom",
                "mode": "DIRECT_API",
                "region": "CN",
                "eligible": True,
                "dfm_passed": True,
                "dfm_issues": [],
                "quote_source": "live_api",
                "unit_price_usd": _fmt(total),
                "subtotal_usd": _fmt(total),
                "shipping_usd": _fmt(ship_usd),
                "estimated_landed_usd": _fmt(total + ship_usd),
                "build_days": 1,
                "shipping_days": ship_days,
                "total_lead_days": 1 + ship_days,
                "parts_results": results,
                "highlights": ["Live LCSC REST stock & C-code match for JLCPCB SMT"],
                "portal_url": PROVIDER_SPECS["lcsc"]["portal_url"],
            }
        except Exception as exc:  # noqa: BLE001
            live_failover = f"LCSC REST API fallback: {type(exc).__name__}"

    total_qty = sum(max(1, int(p.get("quantity") or 1)) for p in parts)
    est_sub = _money(Decimal(str(total_qty * 1.65)))
    ship_usd, ship_days = _shipping_estimate("CN", dest, 0.15)
    highlights = ["Lowest China unit cost; pairs directly with JLCPCB SMT & CN Consolidation Hub"]
    if live_failover:
        highlights.append(live_failover)
    return {
        "provider_id": "lcsc",
        "display_name": PROVIDER_SPECS["lcsc"]["display_name"],
        "domain": "parts_bom",
        "mode": "DIRECT_API",
        "region": "CN",
        "eligible": True,
        "dfm_passed": True,
        "dfm_issues": [],
        "quote_source": "formula_estimate_pre_api",
        "unit_price_usd": _fmt(est_sub),
        "subtotal_usd": _fmt(est_sub),
        "shipping_usd": _fmt(ship_usd),
        "estimated_landed_usd": _fmt(est_sub + ship_usd),
        "build_days": 1,
        "shipping_days": ship_days,
        "total_lead_days": 1 + ship_days,
        "highlights": highlights,
        "portal_url": PROVIDER_SPECS["lcsc"]["portal_url"],
    }


def _quote_consolidation(req: dict[str, Any], *, runtime_dir: pathlib.Path | None, **_kw: Any) -> dict[str, Any]:
    plan = fab.plan_consolidation_hub(req, runtime_dir=runtime_dir, emit_hub_qc_wo=False)
    total = _money(plan["cost_summary_usd"]["total_consolidated"])
    return {
        "provider_id": "cn_consolidation_hub",
        "display_name": PROVIDER_SPECS["cn_consolidation_hub"]["display_name"],
        "domain": "logistics_human",
        "mode": "CONSOLIDATION_HUB",
        "region": "CN",
        "eligible": True,
        "dfm_passed": True,
        "dfm_issues": [],
        "quote_source": "formula_estimate_pre_api",
        "unit_price_usd": _fmt(total),
        "subtotal_usd": _fmt(total),
        "shipping_usd": "0.00",
        "estimated_landed_usd": _fmt(total),
        "build_days": 2,
        "shipping_days": 6,
        "total_lead_days": 8,
        "parcel_splits": plan["parcel_splits"],
        "highlights": [f"Saves ${plan['cost_summary_usd']['estimated_savings']} vs split couriers across {len(plan['parcel_splits'])} hazmat lanes"],
        "portal_url": "local://rwc-consolidation",
    }


def _quote_human_dispatch(req: dict[str, Any], **_kw: Any) -> dict[str, Any]:
    bounty = _money(req.get("bounty_usd") or "15.00")
    return {
        "provider_id": "human_dispatch",
        "display_name": PROVIDER_SPECS["human_dispatch"]["display_name"],
        "domain": "logistics_human",
        "mode": "HUMAN_WO",
        "region": "GLOBAL",
        "eligible": True,
        "dfm_passed": True,
        "dfm_issues": [],
        "quote_source": "local_edge",
        "unit_price_usd": _fmt(bounty),
        "subtotal_usd": _fmt(bounty),
        "shipping_usd": "0.00",
        "estimated_landed_usd": _fmt(bounty),
        "build_days": 1,
        "shipping_days": 0,
        "total_lead_days": 1,
        "highlights": ["Scoped Challenge Nonce + caliper metrology escrow"],
        "portal_url": "local://rwc-dispatch",
    }


def quote_provider(
    provider_id: str,
    req: dict[str, Any],
    *,
    destination_country: str = "US",
    runtime_dir: pathlib.Path | None = None,
    creds: dict[str, str] | None = None,
    http_client: Callable[..., dict[str, Any]] | None = None,
    plugins: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    client = http_client or default_http_json
    active_creds = creds or {}
    dest = (destination_country or "US").strip().upper()
    dispatch_map: dict[str, Callable[..., dict[str, Any]]] = {
        "jlcpcb": _quote_jlcpcb,
        "pcbway": _quote_pcbway,
        "macrofab": _quote_macrofab,
        "oshpark": _quote_oshpark,
        "bambu_local": _quote_bambu_local,
        "jlc3dp_cnc": _quote_jlc3dp_cnc,
        "craftcloud": _quote_craftcloud,
        "xometry": _quote_xometry,
        "sendcutsend": _quote_sendcutsend,
        "nexar_octopart": _quote_nexar,
        "lcsc": _quote_lcsc,
        "cn_consolidation_hub": _quote_consolidation,
        "human_dispatch": _quote_human_dispatch,
    }
    if provider_id in ("mouser", "digikey"):
        return _quote_mouser_or_digikey(provider_id, req, dest=dest, creds=active_creds, http_client=client)
    fn = dispatch_map.get(provider_id)
    if fn is not None:
        return fn(req, dest=dest, runtime_dir=runtime_dir, creds=active_creds, http_client=client)
    plugin_map = plugins if plugins is not None else get_registered_plugins()
    pmanifest = plugin_map.get(provider_id)
    if pmanifest is not None:
        return quote_plugin_provider(
            pmanifest,
            req,
            destination_country=dest,
            creds=active_creds,
            http_client=client,
            shipping_estimate_fn=_shipping_estimate,
        )
    raise ValueError(f"Unknown RealWorld Router provider: {provider_id!r}")
