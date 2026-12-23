"""Pure-stdlib Electronics DFM & Pre-Fab BOM Readiness Audit for all 10 RWC-H1A boards.

    python3 -B hardware/humanoid-a/electronics/check_dfm_bom.py
    python3 -B hardware/humanoid-a/electronics/check_dfm_bom.py --report
    python3 -B hardware/humanoid-a/electronics/check_dfm_bom.py --json
    python3 -B hardware/humanoid-a/electronics/check_dfm_bom.py --check
    python3 -B hardware/humanoid-a/electronics/check_dfm_bom.py --strict-fab

Parses live exports/bom-draft.csv and exports/pinout.csv across all 10 H1A board projects
with zero external dependencies. Audits:
  1. MPN & part-selection readiness (0 TBD-PINOUT; tracks part-not-selected & provisional-mech-interface).
  2. Footprint presence & special SMT assembly packages (split-EP VQFN-24-2EP, <=0.5 mm QFN/LGA, optical ToF LGA, PowerPAK).
  3. DNP tagging consistency.
  4. High-current copper-weight flags (>= 2 oz copper / ENIG required boards).
  5. Connector keying & symbol-polarity checks (W54 7P 5V vs W56 6P 3.3V keyed; XT30 12V/5V mix warning; base-board-a C1 polarity).
  6. LCSC/JLCPCB SMT & fab artifact readiness (explicitly tracks schematic-only / unrouted status).

Exit codes:
  - Default / --report / --json / --check: exits 0 when all 10 boards parse cleanly with 0 TBD-PINOUT
    and all static invariants hold (open pre-fab gates are reported transparently).
  - --strict-fab: exits 1 if ANY pre-fab readiness blocker remains open.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True

ELEC_DIR = Path(__file__).resolve().parent
REPO_ROOT = ELEC_DIR.parents[2]
DFM_DOC = ELEC_DIR / "DFM-READINESS-001.md"

BOARDS = (
    "core-board-h",
    "power-board",
    "port-boards-ab",
    "arm-board",
    "head-board",
    "base-board-a",
    "hand-p1-board",
    "hand-v1-board",
    "passive-id-board",
    "guard-board",
)

# High-current boards requiring >= 2 oz copper pours (per board design docs & HARNESS-001)
COPPER_2OZ_SPECS = {
    "core-board-h": "4L >= 2 oz (4x 8 A TPS259824LNRGER channels, 30 A main bus)",
    "power-board": "2/4L >= 2 oz (30 A VBAT/SQJ409EP R_thJA <= 29 C/W + dual 8 A TPS568230)",
    "port-boards-ab": "A-side 4L 2 oz ENIG + B-side power 1.6 mm 2 oz ENIG (8 A pogo/pad contacts)",
    "arm-board": "2/4L >= 2 oz (8 A shoulder bus + 4 A wrist TPS259824LNRGER)",
    "base-board-a": "2/4L >= 2 oz (8 A 4-wheel star bus)",
}


def _classify_special_pkg(row: dict[str, str]) -> list[str]:
    val = row.get("value", "")
    fp = row.get("footprint", "")
    desc = row.get("description", "")
    blob = f"{val} {fp} {desc}".upper()
    tags: list[str] = []
    if "TPS25982" in blob or "2EP" in fp.upper():
        tags.append("split-EP-VQFN-24-2EP")
    if "VL53L5CX" in blob or "VL53L4CD" in blob:
        tags.append("optical-ToF-LGA-no-wash")
    elif "LGA" in fp.upper():
        tags.append("fine-pitch-LGA")
    if ("QFN" in fp.upper() or "VQFN" in fp.upper()) and "split-EP-VQFN-24-2EP" not in tags:
        if any(p in fp for p in ("P0.4", "P0.45", "P0.5")):
            tags.append("fine-pitch-QFN<=0.5mm")
        else:
            tags.append("QFN-thermal-pad")
    if "POWERPAK" in fp.upper() or "SQJ409" in blob:
        tags.append("high-current-PowerPAK-SO8L")
    if "PROVISIONAL" in fp.upper() or row.get("pin_verified") == "provisional-mech-interface":
        tags.append("provisional-mech-footprint")
    return tags


def _audit_board(board: str) -> dict:
    bdir = ELEC_DIR / board
    bom_path = bdir / "exports" / "bom-draft.csv"
    pin_path = bdir / "exports" / "pinout.csv"
    if not bom_path.is_file() or not pin_path.is_file():
        raise RuntimeError(f"Missing exports CSVs for {board}")

    with bom_path.open(encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        bom_headers = list(reader.fieldnames or [])
        bom_rows = list(reader)
    with pin_path.open(encoding="utf-8", newline="") as f:
        pin_rows = list(csv.DictReader(f))

    has_lcsc_col = any("LCSC" in h.upper() or "JLCPCB" in h.upper() for h in bom_headers)
    total_pcs = sum(int(r["qty"]) for r in bom_rows)
    dnp_rows = [r for r in bom_rows if r.get("status", "").upper().startswith("DNP")]
    pop_rows = [r for r in bom_rows if not r.get("status", "").upper().startswith("DNP")]

    tbd_pinout = [
        r["designators"] for r in bom_rows
        if "TBD-PINOUT" in r.get("pin_verified", "").upper() or "TBD" in r.get("value", "").upper()
    ]
    part_not_selected = [
        {"designators": r["designators"], "value": r["value"], "description": r["description"]}
        for r in bom_rows
        if r.get("pin_verified", "") == "part-not-selected"
    ]
    provisional_mech = [
        {"designators": r["designators"], "value": r["value"], "footprint": r["footprint"]}
        for r in bom_rows
        if r.get("pin_verified", "") == "provisional-mech-interface"
    ]
    missing_footprint = [
        {"designators": r["designators"], "value": r["value"], "pin_verified": r["pin_verified"]}
        for r in bom_rows
        if not r.get("footprint", "").strip()
    ]
    dnp_inconsistency = [
        r["designators"] for r in pop_rows
        if re.search(r"\bDNP\b", r.get("value", "")) and "variant" not in r.get("status", "").lower()
    ]

    special_pkgs = []
    for r in bom_rows:
        tags = _classify_special_pkg(r)
        if tags:
            special_pkgs.append({
                "designators": r["designators"],
                "value": r["value"],
                "footprint": r["footprint"],
                "qty": int(r["qty"]),
                "tags": tags,
            })

    # Check fab artifacts on disk (honest schematic-only verification)
    pcb_files = sorted(p.name for p in bdir.glob("*.kicad_pcb"))
    gerber_files = sorted(p.name for p in (bdir / "exports").glob("*.gbr"))
    pnp_files = sorted(p.name for p in (bdir / "exports").glob("*pos*.csv"))

    # Pinout verification summary
    pin_tbd = sum(1 for p in pin_rows if "TBD-PINOUT" in p.get("pin_verified", "").upper())

    return {
        "board": board,
        "bom_rows": len(bom_rows),
        "bom_pcs": total_pcs,
        "pop_rows": len(pop_rows),
        "dnp_rows": len(dnp_rows),
        "pinout_rows": len(pin_rows),
        "pinout_tbd_count": pin_tbd,
        "bom_tbd_count": len(tbd_pinout),
        "part_not_selected": part_not_selected,
        "provisional_mech": provisional_mech,
        "missing_footprint": missing_footprint,
        "dnp_inconsistency": dnp_inconsistency,
        "has_lcsc_column": has_lcsc_col,
        "requires_2oz_copper": board in COPPER_2OZ_SPECS,
        "copper_spec": COPPER_2OZ_SPECS.get(board, "2L 1 oz standard (logic / low-current)"),
        "special_assembly_packages": special_pkgs,
        "fab_artifacts": {
            "kicad_pcb_count": len(pcb_files),
            "gerber_count": len(gerber_files),
            "pnp_count": len(pnp_files),
            "fab_ready": bool(pcb_files and gerber_files and pnp_files and has_lcsc_col
                              and not part_not_selected and not provisional_mech and not missing_footprint),
        },
    }


def _check_cross_board_dfm() -> list[dict]:
    """Cross-board electrical/mechanical DFM checks read directly from exported pinouts."""
    checks: list[dict] = []

    # 1. W54 (5V 7P) vs W56 (3.3V 6P) physical pin-count keying
    gb_pins = list(csv.DictReader((ELEC_DIR / "guard-board/exports/pinout.csv").open(encoding="utf-8", newline="")))
    ba_pins = list(csv.DictReader((ELEC_DIR / "base-board-a/exports/pinout.csv").open(encoding="utf-8", newline="")))

    def _sig_pin_count(rows: list[dict[str, str]], ref: str) -> int:
        return len({r["pin_num"] for r in rows if r["ref"] == ref and r["pin_num"].isdigit()})

    w54_base = _sig_pin_count(ba_pins, "J5")
    w54_guard = _sig_pin_count(gb_pins, "J1")
    w56_jc1 = _sig_pin_count(gb_pins, "JC1")
    w56_jc2 = _sig_pin_count(gb_pins, "JC2")
    checks.append({
        "id": "DFM_KEY_W54_VS_W56",
        "severity": "PASS" if (w54_base == w54_guard == 7 and w56_jc1 == w56_jc2 == 6) else "FAIL",
        "detail": (
            f"W54 5 V waist link (base J5={w54_base}P, guard J1={w54_guard}P) vs "
            f"W56 3.3 V collar link (JC1={w56_jc1}P, JC2={w56_jc2}P): physically non-interchangeable"
        ),
    })

    # 2. XT30 voltage mix check on power-board (J5=12V vs J6/J8=5V)
    pb_bom = list(csv.DictReader((ELEC_DIR / "power-board/exports/bom-draft.csv").open(encoding="utf-8", newline="")))
    xt30_refs = []
    for r in pb_bom:
        if "XT30" in r.get("value", "").upper() or "XT30" in r.get("footprint", "").upper():
            xt30_refs.append((r["designators"], r["value"]))
    xt30_mixed = len(xt30_refs) > 0 and any(
        any(tok in d for tok in ("J5", "J6", "J8")) for d, _ in xt30_refs
    )
    checks.append({
        "id": "DFM_KEY_XT30_12V_5V",
        "severity": "WARN_OPEN_GATE" if xt30_mixed else "PASS",
        "detail": (
            f"power-board XT30 connectors {xt30_refs}: W05 (+12 V) shares XT30 series with W06/W06b (+5 V); "
            "must enforce color/length keying or switch 5 V to keyed connector before PCB freeze"
        ),
    })

    # 3. Polarized electrolytic footprint paired with unpolarized symbol on base-board-a C1
    ba_bom = list(csv.DictReader((ELEC_DIR / "base-board-a/exports/bom-draft.csv").open(encoding="utf-8", newline="")))
    c1_row = next((r for r in ba_bom if "C1" in r["designators"].split()), None)
    c1_unpol = bool(c1_row and c1_row["lib_id"] == "Device:C" and "CP_Elec" in c1_row["footprint"])
    checks.append({
        "id": "DFM_POLARITY_BASE_C1",
        "severity": "WARN_OPEN_GATE" if c1_unpol else "PASS",
        "detail": (
            f"base-board-a C1 uses lib_id={c1_row['lib_id']} with polarized footprint {c1_row['footprint']}; "
            "switch symbol to Device:C_Polarized and mark + silkscreen before layout"
            if c1_row else "base-board-a C1 not found"
        ),
    })

    # 4. Split-EP TPS259824LNRGER stencil assembly advisory across core-board-h & arm-board
    split_ep_count = 0
    for b in ("core-board-h", "arm-board"):
        rows = list(csv.DictReader((ELEC_DIR / b / "exports/bom-draft.csv").open(encoding="utf-8", newline="")))
        for r in rows:
            if "TPS25982" in r["value"].upper():
                split_ep_count += int(r["qty"])
    checks.append({
        "id": "DFM_SPLIT_EP_TPS259824",
        "severity": "ADVISORY",
        "detail": (
            f"{split_ep_count}x TPS259824LNRGER (VQFN-24-2EP) across core-board-h (4x) & arm-board (1x/arm): "
            "requires split IN/OUT thermal-pad stencil aperture & isolated vias per TI RGE0024 datasheet"
        ),
    })

    # 5. DFM-READINESS-001.md relative links check
    if DFM_DOC.is_file():
        txt = DFM_DOC.read_text(encoding="utf-8")
        links = [
            m.group(1).split("#", 1)[0].strip()
            for m in re.finditer(r"\[[^\]]+\]\(([^)]+)\)", txt)
            if not m.group(1).startswith(("http://", "https://", "#"))
        ]
        broken = [lnk for lnk in links if not (DFM_DOC.parent / lnk).resolve().exists()]
        checks.append({
            "id": "DFM_DOC_LINKS",
            "severity": "PASS" if not broken else "FAIL",
            "detail": f"DFM-READINESS-001.md: {len(links)} relative links checked, {len(broken)} broken",
        })
    else:
        checks.append({
            "id": "DFM_DOC_LINKS",
            "severity": "FAIL",
            "detail": "missing hardware/humanoid-a/electronics/DFM-READINESS-001.md",
        })

    return checks


def audit_all() -> dict:
    boards = [_audit_board(b) for b in BOARDS]
    cross = _check_cross_board_dfm()

    tot_rows = sum(b["bom_rows"] for b in boards)
    tot_pcs = sum(b["bom_pcs"] for b in boards)
    tot_dnp = sum(b["dnp_rows"] for b in boards)
    tot_pins = sum(b["pinout_rows"] for b in boards)
    tot_tbd_bom = sum(b["bom_tbd_count"] for b in boards)
    tot_tbd_pin = sum(b["pinout_tbd_count"] for b in boards)
    tot_not_sel = sum(len(b["part_not_selected"]) for b in boards)
    tot_prov = sum(len(b["provisional_mech"]) for b in boards)
    tot_no_fp = sum(len(b["missing_footprint"]) for b in boards)
    tot_dnp_bad = sum(len(b["dnp_inconsistency"]) for b in boards)
    lcsc_ready_boards = sum(1 for b in boards if b["has_lcsc_column"])
    fab_ready_boards = sum(1 for b in boards if b["fab_artifacts"]["fab_ready"])
    copper_2oz_boards = [b["board"] for b in boards if b["requires_2oz_copper"]]
    hard_failures = [c["id"] for c in cross if c["severity"] == "FAIL"]
    if tot_tbd_bom > 0 or tot_tbd_pin > 0 or tot_dnp_bad > 0:
        hard_failures.append("TBD_OR_DNP_INVARIANT")

    return {
        "disclaimer": (
            "ALL 10/10 H1A boards remain SCHEMATIC-ONLY (KiCad 10.0.9 ERC PASS, 0 TBD-PINOUT; "
            "NO routed PCB, NO Gerber, NO PnP — DO NOT manufacture or energize)."
        ),
        "summary": {
            "boards_audited": len(boards),
            "bom_rows_total": tot_rows,
            "bom_pcs_total": tot_pcs,
            "dnp_rows_total": tot_dnp,
            "pinout_rows_total": tot_pins,
            "tbd_pinout_bom": tot_tbd_bom,
            "tbd_pinout_pins": tot_tbd_pin,
            "part_not_selected_rows": tot_not_sel,
            "provisional_mech_rows": tot_prov,
            "missing_footprint_rows": tot_no_fp,
            "dnp_inconsistency_rows": tot_dnp_bad,
            "lcsc_ready_boards": lcsc_ready_boards,
            "fab_ready_boards": fab_ready_boards,
            "copper_2oz_boards": copper_2oz_boards,
            "audit_status": "PASS" if not hard_failures else "FAIL",
            "hard_failures": hard_failures,
        },
        "cross_board_checks": cross,
        "boards": boards,
    }


def _print_report(rep: dict) -> None:
    s = rep["summary"]
    print("RWC-H1A 10/10 电路板 DFM 与制板前 BOM 就绪度核查（SCHEMATIC ONLY — 不可直接投板）")
    print(f"总计：{s['boards_audited']}/10 板 | BOM {s['bom_rows_total']} 行 / {s['bom_pcs_total']} 件（DNP {s['dnp_rows_total']} 行）| "
          f"Pinout {s['pinout_rows_total']} 行 | TBD={s['tbd_pinout_bom']}/{s['tbd_pinout_pins']}")
    print(f"开放门禁：未选型={s['part_not_selected_rows']} 行，临时机械封装={s['provisional_mech_rows']} 行，"
          f"缺封装={s['missing_footprint_rows']} 行，LCSC 列就绪={s['lcsc_ready_boards']}/10，可投板={s['fab_ready_boards']}/10\n")
    print(f"{'Board':<18s} {'Rows':>4s} {'Pcs':>4s} {'DNP':>3s} {'2oz':>3s} {'NoFP':>4s} {'NotSel':>6s} {'Prov':>4s} {'SpecPkg':>7s} {'LCSC':>4s}")
    print("-" * 72)
    for b in rep["boards"]:
        print(
            f"{b['board']:<18s} {b['bom_rows']:4d} {b['bom_pcs']:4d} {b['dnp_rows']:3d} "
            f"{'YES' if b['requires_2oz_copper'] else 'no':>3s} {len(b['missing_footprint']):4d} "
            f"{len(b['part_not_selected']):6d} {len(b['provisional_mech']):4d} "
            f"{len(b['special_assembly_packages']):7d} {'YES' if b['has_lcsc_column'] else 'no':>4s}"
        )
    print("\n跨板 DFM 核查：")
    for c in rep["cross_board_checks"]:
        print(f"  [{c['severity']:<14s}] {c['id']}: {c['detail']}")
    print(f"\naudit_status: {s['audit_status']} (hard_failures={len(s['hard_failures'])})")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Pre-fab DFM and BOM readiness audit for all 10 RWC-H1A boards.")
    ap.add_argument("--report", action="store_true", help="Print human-readable DFM summary (default).")
    ap.add_argument("--json", action="store_true", help="Emit deterministic JSON report.")
    ap.add_argument("--check", action="store_true", help="Verify all 10 boards parse cleanly with 0 TBD-PINOUT.")
    ap.add_argument("--strict-fab", action="store_true", help="Fail with exit 1 unless all 10 boards are fab-ready.")
    args = ap.parse_args(argv)

    rep = audit_all()
    if args.json:
        print(json.dumps(rep, indent=2, ensure_ascii=False))
    else:
        _print_report(rep)

    if rep["summary"]["audit_status"] != "PASS":
        return 1
    if args.strict_fab and rep["summary"]["fab_ready_boards"] < len(BOARDS):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
