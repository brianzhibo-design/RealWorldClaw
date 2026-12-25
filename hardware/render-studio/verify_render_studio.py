#!/usr/bin/env python3
"""Pure-stdlib CI verifier for RealWorldClaw Style A CMF Constitution & Render Studio.

Requires ZERO Blender (`bpy`) or Pillow (`PIL`) packages so it runs fast in
headless GitHub Actions CI.

Checks:
  1. `hardware/render-studio/cmf_tokens.json` schema (`rwc.cmf_tokens.v1`),
     all 6 canonical Style A materials + supporting studio materials, exact
     #RRGGBB hex formatting, exact IEC 61966-2-1 sRGB -> linear RGB parity,
     physical roughness/metallic/IOR bounds, Signal Orange `#FF4D00` lock,
     AgX color management, camera presets, and honesty captions.
  2. `hardware/render-studio/rwc_studio.py` AST syntax, required public APIs,
     pure-stdlib compatibility when imported without `bpy`, and zero local paths.
  3. `docs/design/RWC-ID-CMF-001.md` and `hardware/render-studio/README.md`:
     existence, all relative Markdown links valid (0 broken), canonical material
     IDs and honest CAD-render labeling rules documented, and zero hygiene hits.

Usage:
  python3 -B hardware/render-studio/verify_render_studio.py
  python3 -B hardware/render-studio/verify_render_studio.py --json
"""

from __future__ import annotations

import argparse
import ast
import json
import math
import re
import sys
from pathlib import Path
from typing import Any

sys.dont_write_bytecode = True

STUDIO_DIR = Path(__file__).resolve().parent
REPO_ROOT = STUDIO_DIR.parent.parent
TOKENS_PATH = STUDIO_DIR / "cmf_tokens.json"
STUDIO_PY_PATH = STUDIO_DIR / "rwc_studio.py"
STUDIO_README_PATH = STUDIO_DIR / "README.md"
CMF_DOC_PATH = REPO_ROOT / "docs" / "design" / "RWC-ID-CMF-001.md"

REQUIRED_MATERIALS: tuple[str, ...] = (
    "PETG_CF_CHARCOAL",
    "PA12_CF_SLATE",
    "TI_GRAY_ANODIZED",
    "STEEL_SOCKET_HARDWARE",
    "STEEL_SOCKET_BLACK_OXIDE",
    "SMOKED_OPTICS_VISOR",
    "SIGNAL_ORANGE_ACCENT",
    "BRUSHED_ALUMINUM_CAN",
    "OBSIDIAN_STUDIO_FLOOR",
)
REQUIRED_PRESETS: tuple[str, ...] = ("hero", "macro", "exploded", "lineup")
REQUIRED_STUDIO_FUNCTIONS: tuple[str, ...] = (
    "load_cmf_tokens",
    "srgb_hex_to_linear_rgba",
    "reset_scene",
    "configure_cycles_studio",
    "build_cmf_materials",
    "build_studio_stage",
    "setup_studio_camera",
    "create_iso4762_socket_screw",
    "import_stl_centered",
    "add_caption",
    "render_single_stl",
    "main",
)

HEX_RE = re.compile(r"^#[0-9A-F]{6}$")
MD_LINK_RE = re.compile(r"\[[^\]]*\]\(([^)]+)\)")
INTERNAL_REVIEW_ID_RE = re.compile(r"\b[ABC]-[0-9]{2}\b")
BANNED_LITERALS: tuple[str, ...] = (
    "Give every " + "AI a body",
    "拥有" + "身体",
    "躯" + "体",
    "底" + "座",
    "赋" + "能",
    "抓" + "手",
    "/Users" + "/",
    "/private" + "/tmp",
    "scratch" + "pad",
)


def _srgb_u8_to_linear(v: int) -> float:
    c = v / 255.0
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _hex_to_linear(hx: str) -> list[float]:
    return [
        round(_srgb_u8_to_linear(int(hx[1:3], 16)), 4),
        round(_srgb_u8_to_linear(int(hx[3:5], 16)), 4),
        round(_srgb_u8_to_linear(int(hx[5:7], 16)), 4),
    ]


def _check_tokens(path: Path) -> tuple[dict[str, Any], list[str]]:
    errs: list[str] = []
    if not path.is_file():
        return {}, [f"Missing {path.relative_to(REPO_ROOT).as_posix()}"]
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("schema") != "rwc.cmf_tokens.v1":
        errs.append(f"cmf_tokens.json schema must be 'rwc.cmf_tokens.v1', got {data.get('schema')!r}")

    cm = data.get("color_management", {})
    if cm.get("engine") != "CYCLES":
        errs.append("color_management.engine must be 'CYCLES'")
    if cm.get("view_transform") != "AgX":
        errs.append("color_management.view_transform must be 'AgX'")
    if "Medium High Contrast" not in str(cm.get("look", "")):
        errs.append("color_management.look must include 'Medium High Contrast'")

    mats = data.get("materials", {})
    for mid in REQUIRED_MATERIALS:
        if mid not in mats:
            errs.append(f"Missing required material {mid!r} in cmf_tokens.json")
            continue
        m = mats[mid]
        hx = m.get("srgb_hex", "")
        if not isinstance(hx, str) or not HEX_RE.match(hx):
            errs.append(f"{mid}: invalid srgb_hex {hx!r}")
        else:
            expected_lin = _hex_to_linear(hx)
            got_lin = m.get("linear_rgb")
            if not (isinstance(got_lin, list) and len(got_lin) == 3):
                errs.append(f"{mid}: linear_rgb must be 3 floats")
            else:
                for ch_idx in range(3):
                    if abs(float(got_lin[ch_idx]) - expected_lin[ch_idx]) > 2e-4:
                        errs.append(
                            f"{mid}: linear_rgb[{ch_idx}]={got_lin[ch_idx]} != IEC sRGB->{expected_lin[ch_idx]}"
                        )
        for bounded in ("metallic", "roughness", "specular_ior_level", "anisotropic", "coat_weight", "coat_roughness"):
            if bounded in m:
                val = m[bounded]
                if not isinstance(val, (int, float)) or isinstance(val, bool) or not (0.0 <= float(val) <= 1.0):
                    errs.append(f"{mid}.{bounded} must be in [0.0, 1.0], got {val!r}")
        ior = m.get("ior")
        if not isinstance(ior, (int, float)) or isinstance(ior, bool) or not (1.0 <= float(ior) <= 2.5):
            errs.append(f"{mid}.ior must be in [1.0, 2.5], got {ior!r}")

    if mats.get("SIGNAL_ORANGE_ACCENT", {}).get("srgb_hex") != "#FF4D00":
        errs.append("SIGNAL_ORANGE_ACCENT.srgb_hex must be exact '#FF4D00'")
    if mats.get("PETG_CF_CHARCOAL", {}).get("srgb_hex") != "#1C1E22":
        errs.append("PETG_CF_CHARCOAL.srgb_hex must be exact '#1C1E22'")

    presets = data.get("camera_presets", {})
    for pr in REQUIRED_PRESETS:
        if pr not in presets:
            errs.append(f"Missing required camera preset {pr!r}")
        else:
            res = presets[pr].get("resolution")
            if not (isinstance(res, list) and len(res) == 2 and all(isinstance(x, int) and x >= 800 for x in res)):
                errs.append(f"camera_presets.{pr}.resolution must be [w, h] >= 800")

    caps = data.get("honesty_captions", {})
    if caps.get("stl_render") != "CAD Render · Unprinted":
        errs.append("honesty_captions.stl_render must be 'CAD Render · Unprinted'")
    if caps.get("concept_render") != "ID v2 Concept CAD Render · Unbuilt":
        errs.append("honesty_captions.concept_render must be 'ID v2 Concept CAD Render · Unbuilt'")

    lighting = data.get("studio_lighting", {})
    for lkey in ("key_light", "rim_light", "fill_light", "overhead_strip"):
        if lkey not in lighting:
            errs.append(f"Missing studio_lighting.{lkey}")
        else:
            e = lighting[lkey].get("energy_at_1m_w")
            if not isinstance(e, (int, float)) or not math.isfinite(float(e)) or float(e) <= 0.0:
                errs.append(f"studio_lighting.{lkey}.energy_at_1m_w must be positive")

    meta = {
        "schema": data.get("schema"),
        "material_count": len(mats),
        "camera_preset_count": len(presets),
        "view_transform": cm.get("view_transform"),
        "look": cm.get("look"),
    }
    return meta, errs


def _check_studio_ast(path: Path) -> tuple[dict[str, Any], list[str]]:
    errs: list[str] = []
    if not path.is_file():
        return {}, [f"Missing {path.relative_to(REPO_ROOT).as_posix()}"]
    src = path.read_text(encoding="utf-8")
    tree = ast.parse(src, filename=str(path))
    funcs = {node.name for node in tree.body if isinstance(node, ast.FunctionDef)}
    missing = [fn for fn in REQUIRED_STUDIO_FUNCTIONS if fn not in funcs]
    for fn in missing:
        errs.append(f"rwc_studio.py missing required top-level function {fn!r}")

    # Verify pure-stdlib importability without Blender by invoking srgb_hex_to_linear_rgba
    if str(STUDIO_DIR) not in sys.path:
        sys.path.insert(0, str(STUDIO_DIR))
    import rwc_studio  # noqa: PLC0415

    tok = rwc_studio.load_cmf_tokens()
    rgba = rwc_studio.srgb_hex_to_linear_rgba(tok["materials"]["SIGNAL_ORANGE_ACCENT"]["srgb_hex"])
    if abs(rgba[0] - 1.0) > 1e-4 or abs(rgba[1] - 0.0742) > 2e-4 or abs(rgba[2]) > 1e-4:
        errs.append(f"rwc_studio.srgb_hex_to_linear_rgba('#FF4D00') unexpected {rgba}")

    return {"functions_verified": len(REQUIRED_STUDIO_FUNCTIONS) - len(missing), "has_blender_here": rwc_studio.HAS_BLENDER}, errs


def _check_markdown_file(md_path: Path, required_tokens: tuple[str, ...]) -> tuple[int, list[str]]:
    errs: list[str] = []
    rel = md_path.relative_to(REPO_ROOT).as_posix()
    if not md_path.is_file():
        return 0, [f"Missing {rel}"]
    text = md_path.read_text(encoding="utf-8")
    for token in required_tokens:
        if token not in text:
            errs.append(f"{rel}: missing required reference {token!r}")

    checked = 0
    for m in MD_LINK_RE.finditer(text):
        target = m.group(1).strip().split("#", 1)[0]
        if not target or target.startswith(("http://", "https://", "mailto:")) or any(c in target for c in "<>*"):
            continue
        checked += 1
        resolved = (md_path.parent / target).resolve()
        if not resolved.exists():
            errs.append(f"{rel}: broken markdown link {target!r}")
    return checked, errs


def _check_hygiene(paths: list[Path]) -> list[str]:
    errs: list[str] = []
    for p in paths:
        if not p.is_file() or p == Path(__file__).resolve():
            continue
        rel = p.relative_to(REPO_ROOT).as_posix()
        for ln, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
            for phrase in BANNED_LITERALS:
                if phrase in line:
                    errs.append(f"{rel}:{ln}: banned literal {phrase!r}")
            m = INTERNAL_REVIEW_ID_RE.search(line)
            if m:
                errs.append(f"{rel}:{ln}: internal review ID {m.group(0)!r}")
    return errs


def run_all() -> dict[str, Any]:
    errors: list[str] = []
    tok_meta, tok_errs = _check_tokens(TOKENS_PATH)
    errors.extend(tok_errs)

    ast_meta, ast_errs = _check_studio_ast(STUDIO_PY_PATH)
    errors.extend(ast_errs)

    doc_links, doc_errs = _check_markdown_file(
        CMF_DOC_PATH,
        (
            "PETG_CF_CHARCOAL",
            "PA12_CF_SLATE",
            "TI_GRAY_ANODIZED",
            "STEEL_SOCKET_HARDWARE",
            "SMOKED_OPTICS_VISOR",
            "SIGNAL_ORANGE_ACCENT",
            "#FF4D00",
            "CAD Render · Unprinted",
            "ID v2 Concept CAD Render · Unbuilt",
        ),
    )
    errors.extend(doc_errs)

    readme_links, readme_errs = _check_markdown_file(
        STUDIO_README_PATH,
        (
            "RWC-ID-CMF-001.md",
            "cmf_tokens.json",
            "rwc_studio.py",
            "verify_render_studio.py",
            "CAD Render · Unprinted",
        ),
    )
    errors.extend(readme_errs)

    hygiene_errs = _check_hygiene([TOKENS_PATH, STUDIO_PY_PATH, STUDIO_README_PATH, CMF_DOC_PATH])
    errors.extend(hygiene_errs)

    return {
        "ok": len(errors) == 0,
        "tokens": tok_meta,
        "studio_ast": {
            "functions_verified": ast_meta.get("functions_verified", 0),
        },
        "markdown_links_checked": doc_links + readme_links,
        "hygiene_hits": len(hygiene_errs),
        "errors": errors,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Verify RealWorldClaw Style A CMF & Blender Render Studio.")
    ap.add_argument("--json", action="store_true", help="Emit deterministic JSON report.")
    args = ap.parse_args(argv)

    report = run_all()
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        status = "PASS" if report["ok"] else "FAIL"
        t = report["tokens"]
        print(f"verify_render_studio [{status}]")
        print(
            f"  CMF tokens : {t.get('schema')} | {t.get('material_count')} materials | "
            f"{t.get('camera_preset_count')} presets | {t.get('view_transform')} ({t.get('look')})"
        )
        print(
            f"  Studio AST : {report['studio_ast']['functions_verified']}/{len(REQUIRED_STUDIO_FUNCTIONS)} APIs | "
            f"links={report['markdown_links_checked']} | hygiene_hits={report['hygiene_hits']}"
        )
        for err in report["errors"]:
            print(f"  ERROR: {err}", file=sys.stderr)
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
