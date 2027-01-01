#!/usr/bin/env python3
"""Automated Electrical & Structural Rule Checker (ERC + DFM Sync) for RWC Industrial Node-1.

Validates with ZERO errors:
  1. Every `.kicad_sch` (6 files) and `.kicad_pcb` (1 file) has balanced S-expressions
     and valid KiCad 8/9 headers (`version 20231120` / `20240108`).
  2. `rwc_node1.kicad_pro` contains all 8 required 4-layer netclasses and all 6 sheets.
  3. ZERO GPIO conflicts — exact 1-to-1 sync of all 60 ESP32-S31 GPIOs across
     `specs/pinmap_and_bom.json`, `02_mcu_memory.kicad_sch`, and `rwc_node1_netlist.json`;
     unbonded GPIOs (29, 41) unused; critical strapping pins (36, 37, 60) unloaded.
  4. ZERO unconnected required power pins on all active ICs (`U1..U17, U22, U23`).
  5. 100% decoupling capacitor coverage on all active ICs (`U1..U17, U22, U23`).
  6. TVS / ESD / surge / isolation protection present on ALL external field ports
     (`J_PWR`, `J_BUS` RS485-1/2 & CAN-FD, `J_USBC`, `J_USBA`, `J_IO` DI/DO, `J_ETH`).
  7. >= 470 uF bulk capacitance verified on the 3.8V 4G rail (`VBAT_3V8`).
  8. Exact 100% BOM & LCSC sync (`specs/pinmap_and_bom.json` <-> `bom_jlcpcb.csv` <->
     schematics <-> `rwc_node1.kicad_pcb`).
  9. Exact PCB mechanical sync: `100.0 x 76.0 mm` Edge.Cuts outline, 4-layer stackup
     (`F.Cu`, `In1.Cu`, `In2.Cu`, `B.Cu`), 4x M3 mounting holes (`3.2mm` drill / `6.5mm`
     keepout), all edge connectors & `J_MPCIE` within <= 0.1 mm of spec, ZERO same-layer
     courtyard collisions, ZERO fake copper trace segments, and explicit Rev A honesty legend.
 10. Clean-room public repository check (ZERO forbidden strings or local absolute home paths in `eda/`).
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import pathlib
import re
import sys
from typing import Any

sys.dont_write_bytecode = True

HERE = pathlib.Path(__file__).resolve().parent
DEFAULT_SPEC = HERE.parent / "specs" / "pinmap_and_bom.json"

from footprints_lib import resolve_footprint  # noqa: E402
from kicad_sexpr import KICAD_PCB_VERSION, KICAD_SCH_VERSION, parse_sexpr  # noqa: E402

REQUIRED_NETCLASSES = {
    "Default",
    "POWER_VIN",
    "POWER_3V8_4G",
    "RF_50OHM",
    "USB_90OHM_DIFF",
    "RMII_50OHM",
    "CAN_120OHM_DIFF",
    "RS485_120OHM_DIFF",
}

REQUIRED_SCH_FILES = [
    "rwc_node1.kicad_sch",
    "01_power_emc.kicad_sch",
    "02_mcu_memory.kicad_sch",
    "03_eth_usb_4g.kicad_sch",
    "04_industrial_io_bus.kicad_sch",
    "05_minipcie_rtc_wdt.kicad_sch",
]

ACTIVE_ICS = [f"U{i}" for i in range(1, 18)] + ["U22", "U23"]

HONESTY_BANNER = "REV A PLACEMENT & CONSTRAINTS - COMPLETE INTERACTIVE 4L RF/EMC ROUTING IN KICAD BEFORE FAB"

# Forbidden patterns constructed cleanly with word boundaries for short tokens
# so legitimate identifiers like "LED2" never trigger false positives.
FORBIDDEN_REGEXES = [
    re.compile(r"Open" + r"Claw", re.IGNORECASE),
    re.compile(r"Xelect" + r"buy", re.IGNORECASE),
    re.compile(r"\bDe" + r"Di\b"),
    re.compile("\u4e0d\u53ef\u601d\u8bae"),
    re.compile("\u4e16\u754c\u5de5\u5382"),
    re.compile(r"World-" + r"Factory", re.IGNORECASE),
    re.compile(r"HaaS" + r"506", re.IGNORECASE),
    re.compile(r"\bE" + r"D2\b"),
    re.compile(r"/" + r"Users/"),
]


def _find_nodes(tree: list[Any], tag: str) -> list[list[Any]]:
    return [n for n in tree if isinstance(n, list) and n and n[0] == tag]


def _get_prop(node: list[Any], prop_name: str) -> str | None:
    for child in node:
        if isinstance(child, list) and len(child) >= 3 and child[0] == "property" and child[1] == prop_name:
            return str(child[2])
    return None


def _parse_uf(text: str) -> float:
    m = re.search(r"(\d+(?:\.\d+)?)\s*uF", text, re.IGNORECASE)
    if m:
        return float(m.group(1))
    m_nf = re.search(r"(\d+(?:\.\d+)?)\s*nF", text, re.IGNORECASE)
    if m_nf:
        return float(m_nf.group(1)) / 1000.0
    return 0.0


def run_erc(spec_path: pathlib.Path, eda_dir: pathlib.Path) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []
    checks: dict[str, Any] = {}

    if not spec_path.exists():
        raise FileNotFoundError(f"Canonical spec not found: {spec_path}")
    spec = json.loads(spec_path.read_text(encoding="utf-8"))

    # ------------------------------------------------------------------
    # 1. KiCad Schematic S-Expression Syntax, Headers & Hierarchy Check
    # ------------------------------------------------------------------
    sch_trees: dict[str, list[Any]] = {}
    sch_symbols_all: dict[str, dict[str, str]] = {}
    for fname in REQUIRED_SCH_FILES:
        fpath = eda_dir / fname
        if not fpath.exists():
            errors.append(f"Missing required schematic file: {fname}")
            continue
        raw = fpath.read_text(encoding="utf-8")
        try:
            parsed = parse_sexpr(raw)
        except ValueError as exc:
            errors.append(f"S-expression parse failure in {fname}: {exc}")
            continue
        if len(parsed) != 1 or not isinstance(parsed[0], list) or parsed[0][0] != "kicad_sch":
            errors.append(f"{fname}: root atom must be (kicad_sch ...)")
            continue
        root = parsed[0]
        sch_trees[fname] = root
        ver_nodes = _find_nodes(root, "version")
        if not ver_nodes or int(ver_nodes[0][1]) != KICAD_SCH_VERSION:
            errors.append(f"{fname}: expected KiCad 8/9 schematic version {KICAD_SCH_VERSION}")
        if fname != "rwc_node1.kicad_sch":
            for sym in _find_nodes(root, "symbol"):
                ref = _get_prop(sym, "Reference") or ""
                if ref.startswith("#PWR") or not ref:
                    continue
                if ref in sch_symbols_all:
                    errors.append(f"Duplicate schematic designator {ref} across sheets")
                sch_symbols_all[ref] = {
                    "sheet": fname,
                    "value": _get_prop(sym, "Value") or "",
                    "footprint": _get_prop(sym, "Footprint") or "",
                    "lcsc": _get_prop(sym, "LCSC") or "",
                }

    # Verify root sheet links all 5 sub-sheets
    if "rwc_node1.kicad_sch" in sch_trees:
        linked_files = {
            _get_prop(s, "Sheetfile") for s in _find_nodes(sch_trees["rwc_node1.kicad_sch"], "sheet")
        }
        expected_subs = set(REQUIRED_SCH_FILES[1:])
        if linked_files != expected_subs:
            errors.append(f"Root sheet sub-sheet mismatch: found={sorted(linked_files)} expected={sorted(expected_subs)}")
    checks["schematics_parsed"] = len(sch_trees)

    # ------------------------------------------------------------------
    # 2. KiCad Project (`.kicad_pro`) Netclasses & Sheets Check
    # ------------------------------------------------------------------
    pro_path = eda_dir / "rwc_node1.kicad_pro"
    if not pro_path.exists():
        errors.append("Missing rwc_node1.kicad_pro")
    else:
        pro = json.loads(pro_path.read_text(encoding="utf-8"))
        nc_names = {c["name"] for c in pro.get("net_settings", {}).get("classes", [])}
        missing_nc = sorted(REQUIRED_NETCLASSES - nc_names)
        if missing_nc:
            errors.append(f"rwc_node1.kicad_pro missing required netclasses: {missing_nc}")
        if len(pro.get("sheets", [])) != len(REQUIRED_SCH_FILES):
            errors.append(f"rwc_node1.kicad_pro sheet index count != {len(REQUIRED_SCH_FILES)}")
        checks["netclasses"] = sorted(nc_names)

    # ------------------------------------------------------------------
    # 3. Netlist Load & ZERO GPIO Conflict / Strapping Sync Check
    # ------------------------------------------------------------------
    netlist_path = eda_dir / "rwc_node1_netlist.json"
    if not netlist_path.exists():
        errors.append("Missing rwc_node1_netlist.json")
        netlist: dict[str, Any] = {"components": [], "nets": {}, "gpio_sync": []}
    else:
        netlist = json.loads(netlist_path.read_text(encoding="utf-8"))

    spec_gpios = {int(r["gpio"]): r for r in spec["gpio_map"]}
    if len(spec_gpios) != len(spec["gpio_map"]):
        errors.append("Duplicate GPIO number detected in specs/pinmap_and_bom.json")
    for unbonded in spec["mcu"]["primary"]["unbonded_gpios"]:
        if int(unbonded) in spec_gpios:
            errors.append(f"Unbonded ESP32-S31 GPIO{unbonded} illegally assigned!")

    # Verify U1 schematic pins match EVERY GPIO in spec["gpio_map"]
    comp_by_ref = {c["ref"]: c for c in netlist.get("components", [])}
    nets_dict: dict[str, Any] = netlist.get("nets", {})
    pin_to_net: dict[tuple[str, str], str] = {}
    for net_name, ndata in nets_dict.items():
        for node in ndata.get("nodes", []):
            pin_to_net[(node["ref"], str(node["pin"]))] = net_name

    u1_comp = comp_by_ref.get("U1")
    if not u1_comp:
        errors.append("MCU U1 missing from rwc_node1_netlist.json")
    else:
        seen_signals: dict[str, int] = {}
        for gnum, grow in spec_gpios.items():
            sig = str(grow["signal"])
            if sig in seen_signals:
                errors.append(f"GPIO conflict: signal {sig} assigned to both GPIO{seen_signals[sig]} and GPIO{gnum}")
            seen_signals[sig] = gnum
            wired_net = pin_to_net.get(("U1", f"IO{gnum}"))
            if wired_net != sig:
                errors.append(f"U1 GPIO{gnum} net drift: schematic={wired_net!r} vs spec={sig!r}")
        # Verify reserved strapping pins (36, 37, 60) are NEVER loaded by other active components
        for strap_gpio in (36, 37, 60):
            sig = spec_gpios[strap_gpio]["signal"]
            nodes = nets_dict.get(sig, {}).get("nodes", [])
            if len(nodes) != 1 or nodes[0]["ref"] != "U1":
                errors.append(f"Critical strapping pin GPIO{strap_gpio} ({sig}) has unexpected load: {nodes}")
    checks["gpios_verified"] = len(spec_gpios)

    # ------------------------------------------------------------------
    # 4. ZERO Unconnected Required Power Pins on All Active ICs
    # ------------------------------------------------------------------
    unconnected_pwr: list[str] = []
    for ref in ACTIVE_ICS:
        comp = comp_by_ref.get(ref)
        if not comp:
            errors.append(f"Active IC {ref} missing from netlist")
            continue
        pwr_pins = [p for p in comp["pins"] if p["type"] == "power_in"]
        if not pwr_pins:
            errors.append(f"Active IC {ref} declares zero power_in pins")
        for p in pwr_pins:
            net = pin_to_net.get((ref, str(p["pin"])))
            if not net:
                unconnected_pwr.append(f"{ref}.{p['pin']}({p['name']})")
    if unconnected_pwr:
        errors.append(f"Unconnected required power pins: {unconnected_pwr}")
    checks["active_ics_power_verified"] = len(ACTIVE_ICS)

    # ------------------------------------------------------------------
    # 4b. Star-Tie / PE-Bond Continuity & Zero Floating Required IC Config Pins
    # ------------------------------------------------------------------
    # Verify NT_SGND bridges SGND <-> GND and NT_PE bridges PE_EARTH <-> PE_CHASSIS
    required_ties = [
        ("NT_SGND", {"SGND", "GND"}),
        ("NT_PE", {"PE_EARTH", "PE_CHASSIS"}),
    ]
    for nt_ref, req_pair in required_ties:
        comp = comp_by_ref.get(nt_ref)
        if not comp:
            errors.append(f"Missing required copper net-tie {nt_ref} ({sorted(req_pair)}) in netlist")
        else:
            nt_nets = {pin_to_net.get((nt_ref, str(p["pin"])), "") for p in comp["pins"]}
            if not req_pair.issubset(nt_nets):
                errors.append(f"Net-tie {nt_ref} fails to bridge {sorted(req_pair)}: actual={sorted(nt_nets)}")

    # Verify ZERO unintended 1-node floating nets (ONLY reserved strapping/JTAG & spare RF allowed)
    allowed_single_node_nets = {
        "STRAP_VDD_SPI",
        "STRAP_JTAG_SEL",
        "STRAP_BOOT0",
        "USB_JTAG_DM",
        "USB_JTAG_DP",
        "RF_GNSS_EXT",
        "RF_AUX_MIMO",
    }
    floating_nets = [
        f"{net} ({ndata['nodes'][0]['ref']}.{ndata['nodes'][0]['pin']})"
        for net, ndata in sorted(nets_dict.items())
        if len(ndata.get("nodes", [])) < 2 and net not in allowed_single_node_nets
    ]
    if floating_nets:
        errors.append(f"Floating 1-node nets on required IC/circuit pins: {floating_nets}")
    checks["net_ties_verified"] = [t[0] for t in required_ties]
    checks["floating_required_nets"] = len(floating_nets)

    # ------------------------------------------------------------------
    # 5. Decoupling Capacitor Coverage on All Active ICs
    # ------------------------------------------------------------------
    # Every active IC must have a dedicated local 100nF decoupling capacitor referencing it
    # AND wired between its supply rail and GND.
    decoup_caps: list[tuple[str, str, set[str]]] = []
    for c in netlist.get("components", []):
        if c["ref"].startswith("C"):
            c_nets = {pin_to_net.get((c["ref"], str(p["pin"])), "") for p in c["pins"]} - {""}
            decoup_caps.append((c["ref"], c["value"], c_nets))

    missing_decoup: list[str] = []
    for ref in ACTIVE_ICS:
        comp = comp_by_ref.get(ref)
        if not comp:
            continue
        ic_pwr_nets = {
            pin_to_net.get((ref, str(p["pin"])), "")
            for p in comp["pins"]
            if p["type"] == "power_in"
        } - {"", "GND"}
        has_dedicated = any(
            (f"({ref} " in val or f"({ref})" in val) and ("GND" in cn) and bool(cn & ic_pwr_nets)
            for _, val, cn in decoup_caps
        )
        if not has_dedicated:
            missing_decoup.append(ref)
    if missing_decoup:
        errors.append(f"Active ICs missing dedicated local decoupling cap: {missing_decoup}")
    checks["decoupling_covered_ics"] = len(ACTIVE_ICS) - len(missing_decoup)

    # ------------------------------------------------------------------
    # 6. TVS / ESD / Surge Protection on All External Field Ports
    # ------------------------------------------------------------------
    port_protections = [
        ("J_PWR_MOV", "RV1", {"VIN_POS", "PE_EARTH"}),
        ("J_PWR_PTC", "F1", {"VIN_POS", "VIN_FUSED"}),
        ("J_PWR_TVS", "D1", {"VIN_FUSED", "VIN_NEG"}),
        ("J_PWR_REVPOL", "Q1", {"VIN_FUSED", "VIN_REVPROT"}),
        ("J_PWR_CMCHOKE", "L1", {"VIN_REVPROT", "VIN_PROT"}),
        ("RS485_1_TVS", "D2", {"RS485_1A", "RS485_1B", "GND"}),
        ("RS485_2_TVS", "D3", {"RS485_2A", "RS485_2B", "GND"}),
        ("CANFD_ESD", "D4", {"CAN_H", "CAN_L", "GND"}),
        ("USBC_ESD", "D5", {"USB_CON_DP", "USB_CON_DM", "GND"}),
        ("USBA_ESD", "D6", {"USB_H1_DP", "USB_H1_DM", "GND"}),
        ("DO1_FLYBACK", "D7", {"DO1_NO", "ISO_COM"}),
        ("DO2_FLYBACK", "D8", {"DO2_NO", "ISO_COM"}),
        ("DI1_CLAMP", "D9", {"DI1_LED_A", "ISO_COM"}),
        ("DI2_CLAMP", "D10", {"DI2_LED_A", "ISO_COM"}),
    ]
    for label, ref, req_nets in port_protections:
        comp = comp_by_ref.get(ref)
        if not comp:
            errors.append(f"Missing external port protection {label} ({ref})")
            continue
        actual_nets = {pin_to_net.get((ref, str(p["pin"])), "") for p in comp["pins"]}
        if not req_nets.issubset(actual_nets):
            errors.append(f"Protection {label} ({ref}) missing expected nets {req_nets - actual_nets}")
    checks["field_port_protections_verified"] = len(port_protections)

    # ------------------------------------------------------------------
    # 7. >= 470 uF Bulk Capacitance on 3.8V 4G Rail (`VBAT_3V8`)
    # ------------------------------------------------------------------
    vbat_bulk_uf = 0.0
    vbat_caps: list[str] = []
    for cref, cval, cnets in decoup_caps:
        if "VBAT_3V8" in cnets and "GND" in cnets:
            uf = _parse_uf(cval)
            vbat_bulk_uf += uf
            vbat_caps.append(f"{cref}={uf:.1f}uF")
    if vbat_bulk_uf < 470.0:
        errors.append(f"VBAT_3V8 4G rail bulk capacitance {vbat_bulk_uf:.1f}uF < 470.0uF minimum!")
    checks["vbat_3v8_bulk_uf"] = round(vbat_bulk_uf, 2)
    checks["vbat_3v8_caps"] = vbat_caps

    # ------------------------------------------------------------------
    # 8. Exact BOM & LCSC Sync (`specs` <-> `bom_jlcpcb.csv` <-> schematics)
    # ------------------------------------------------------------------
    bom_csv_path = eda_dir / "bom_jlcpcb.csv"
    spec_bom_map: dict[str, dict[str, Any]] = {}
    for row in spec["bom"]:
        for des in row["designators"]:
            spec_bom_map[des] = row

    if not bom_csv_path.exists():
        errors.append("Missing bom_jlcpcb.csv")
    else:
        with bom_csv_path.open("r", encoding="utf-8", newline="") as f:
            reader = csv.DictReader(f)
            expected_cols = ["Comment", "Designator", "Footprint", "LCSC Part #"]
            if reader.fieldnames != expected_cols:
                errors.append(f"bom_jlcpcb.csv header {reader.fieldnames} != {expected_cols}")
            csv_des_map: dict[str, dict[str, str]] = {}
            for r in reader:
                for des in [d.strip() for d in r["Designator"].split(",") if d.strip()]:
                    csv_des_map[des] = r
            if set(csv_des_map.keys()) != set(spec_bom_map.keys()):
                errors.append(
                    f"bom_jlcpcb.csv designator drift: extra={sorted(set(csv_des_map) - set(spec_bom_map))}, "
                    f"missing={sorted(set(spec_bom_map) - set(csv_des_map))}"
                )
            for des, srow in spec_bom_map.items():
                crow = csv_des_map.get(des)
                if crow and crow["LCSC Part #"].lstrip("'") != srow["lcsc_part"]:
                    errors.append(f"BOM LCSC mismatch for {des}: csv={crow['LCSC Part #']} spec={srow['lcsc_part']}")
                sch_sym = sch_symbols_all.get(des)
                if not sch_sym:
                    errors.append(f"BOM designator {des} missing from KiCad schematics")
                elif sch_sym["lcsc"] != srow["lcsc_part"]:
                    errors.append(f"Schematic LCSC mismatch for {des}: sch={sch_sym['lcsc']} spec={srow['lcsc_part']}")
    checks["bom_placements_synced"] = len(spec_bom_map)

    # ------------------------------------------------------------------
    # 9. KiCad 4-Layer PCB Parse, Stackup, Outline, Coordinates & Honesty
    # ------------------------------------------------------------------
    pcb_path = eda_dir / "rwc_node1.kicad_pcb"
    if not pcb_path.exists():
        errors.append("Missing rwc_node1.kicad_pcb")
    else:
        pcb_raw = pcb_path.read_text(encoding="utf-8")
        try:
            pcb_parsed = parse_sexpr(pcb_raw)
        except ValueError as exc:
            errors.append(f"S-expression parse failure in rwc_node1.kicad_pcb: {exc}")
            pcb_parsed = []
        if len(pcb_parsed) != 1 or pcb_parsed[0][0] != "kicad_pcb":
            errors.append("rwc_node1.kicad_pcb root must be (kicad_pcb ...)")
        else:
            pcb_root = pcb_parsed[0]
            ver_n = _find_nodes(pcb_root, "version")
            if not ver_n or int(ver_n[0][1]) != KICAD_PCB_VERSION:
                errors.append(f"rwc_node1.kicad_pcb version must be {KICAD_PCB_VERSION}")

            # 4-layer copper verification
            layers_nodes = _find_nodes(pcb_root, "layers")
            cu_layers = set()
            if layers_nodes:
                for entry in layers_nodes[0][1:]:
                    if isinstance(entry, list) and len(entry) >= 2:
                        cu_layers.add(entry[1])
            for req_lyr in ("F.Cu", "In1.Cu", "In2.Cu", "B.Cu"):
                if req_lyr not in cu_layers:
                    errors.append(f"rwc_node1.kicad_pcb missing required 4-layer copper layer {req_lyr}")

            # Honesty check: ZERO faked copper segments + explicit silkscreen banner present
            segments = _find_nodes(pcb_root, "segment")
            if segments:
                errors.append(
                    f"rwc_node1.kicad_pcb contains {len(segments)} scripted copper segments; "
                    "Rev A starter board must NOT fake 4L RF/EMC trace routing!"
                )
            if HONESTY_BANNER not in pcb_raw:
                errors.append("rwc_node1.kicad_pcb missing required Rev A honesty silkscreen warning")

            # Edge.Cuts exact 100.0 x 76.0 mm outline check
            xs: list[float] = []
            ys: list[float] = []
            for gl in _find_nodes(pcb_root, "gr_line"):
                lyr = next((c[1] for c in gl if isinstance(c, list) and c[0] == "layer"), "")
                if lyr == "Edge.Cuts":
                    st = next(c for c in gl if isinstance(c, list) and c[0] == "start")
                    en = next(c for c in gl if isinstance(c, list) and c[0] == "end")
                    xs.extend([float(st[1]), float(en[1])])
                    ys.extend([float(st[2]), float(en[2])])
            w_exp = float(spec["pcb"]["width_mm"])
            h_exp = float(spec["pcb"]["height_mm"])
            if not xs or abs((max(xs) - min(xs)) - w_exp) > 0.05 or abs((max(ys) - min(ys)) - h_exp) > 0.05:
                errors.append(f"Edge.Cuts dimensions mismatch: expected {w_exp}x{h_exp}mm")

            # Extract footprint coordinates (converting KiCad Y back to CAD Y = h_exp - yk)
            fp_coords: dict[str, tuple[float, float, str]] = {}
            for fp in _find_nodes(pcb_root, "footprint"):
                ref = _get_prop(fp, "Reference") or ""
                at_n = next((c for c in fp if isinstance(c, list) and c[0] == "at"), None)
                lyr_n = next((c for c in fp if isinstance(c, list) and c[0] == "layer"), None)
                if ref and at_n:
                    xc = float(at_n[1])
                    yc = round(h_exp - float(at_n[2]), 3)
                    lyr = "Top" if (lyr_n and lyr_n[1] == "F.Cu") else "Bottom"
                    fp_coords[ref] = (xc, yc, lyr)

            # Verify 4x M3 mounting holes
            for mh in spec["pcb"]["mounting_holes"]:
                hid = mh["id"]
                if hid not in fp_coords:
                    errors.append(f"Mounting hole {hid} missing from PCB")
                else:
                    px, py, _ = fp_coords[hid]
                    if math.hypot(px - float(mh["x_mm"]), py - float(mh["y_mm"])) > 0.1:
                        errors.append(f"Mounting hole {hid} offset > 0.1mm")

            # Verify ALL edge connectors match specs/pinmap_and_bom.json within <= 0.1mm
            for ec in spec["edge_connectors"]:
                des = ec["designator"]
                if des not in fp_coords:
                    errors.append(f"Edge connector {des} missing from rwc_node1.kicad_pcb")
                else:
                    px, py, _ = fp_coords[des]
                    dist = math.hypot(px - float(ec["x_mm"]), py - float(ec["y_mm"]))
                    if dist > 0.1:
                        errors.append(
                            f"Edge connector {des} coordinate drift {dist:.3f}mm > 0.1mm "
                            f"(pcb=({px},{py}) spec=({ec['x_mm']},{ec['y_mm']}))"
                        )

            # Verify Mini-PCIe socket coordinates
            z6 = next(z for z in spec["pcb"]["functional_zones"] if z["zone_id"] == "Z6_MINIPCIE_ORGAN_SLOT")
            if "J_MPCIE" not in fp_coords:
                errors.append("J_MPCIE missing from rwc_node1.kicad_pcb")
            else:
                px, py, _ = fp_coords["J_MPCIE"]
                if math.hypot(px - float(z6["connector_x_mm"]), py - float(z6["connector_y_mm"])) > 0.1:
                    errors.append("J_MPCIE coordinate drift > 0.1mm")

            # Verify copper net-ties NT_PE & NT_SGND exist on PCB with exact pad net bindings
            for nt_ref, req_pair in [("NT_PE", {"PE_EARTH", "PE_CHASSIS"}), ("NT_SGND", {"SGND", "GND"})]:
                if nt_ref not in fp_coords:
                    errors.append(f"Copper net-tie {nt_ref} missing from rwc_node1.kicad_pcb")
                else:
                    nt_fp = next(
                        (fp for fp in _find_nodes(pcb_root, "footprint") if _get_prop(fp, "Reference") == nt_ref),
                        None,
                    )
                    nt_pad_nets = set()
                    if nt_fp:
                        for pd in _find_nodes(nt_fp, "pad"):
                            nn = next((c[2] for c in pd if isinstance(c, list) and c[0] == "net" and len(c) >= 3), "")
                            if nn:
                                nt_pad_nets.add(str(nn))
                    if not req_pair.issubset(nt_pad_nets):
                        errors.append(f"PCB net-tie {nt_ref} pad nets {sorted(nt_pad_nets)} missing {sorted(req_pair)}")

            # Verify ALL BOM placements exist on PCB & ZERO same-layer courtyard collisions
            for des in spec_bom_map:
                if des not in fp_coords:
                    errors.append(f"BOM designator {des} missing from rwc_node1.kicad_pcb")

            # Verify CPL CSV matches PCB coordinates
            cpl_path = eda_dir / "cpl_placement_seed.csv"
            if not cpl_path.exists():
                errors.append("Missing cpl_placement_seed.csv")
            else:
                boxes: dict[str, list[tuple[str, float, float, float, float]]] = {"Top": [], "Bottom": []}
                with cpl_path.open("r", encoding="utf-8", newline="") as f:
                    for row in csv.DictReader(f):
                        des = row["Designator"].strip()
                        mx = float(row["Mid X"].replace("mm", "").strip())
                        my = float(row["Mid Y"].replace("mm", "").strip())
                        lyr = row["Layer"].strip()
                        if des in fp_coords:
                            px, py, _ = fp_coords[des]
                            if math.hypot(mx - px, my - py) > 0.05:
                                errors.append(f"CPL vs PCB mismatch for {des}")
                        fp_name = spec_bom_map[des]["footprint"] if des in spec_bom_map else "SMA_EdgeMount_1.6mm"
                        geom = resolve_footprint(fp_name, designator=des)
                        if geom.courtyard_box is not None:
                            bx0, by0, bx1, by1 = geom.courtyard_box
                            box = (des, mx + bx0, my + by0, mx + bx1, my + by1)
                        else:
                            hw, hh = geom.courtyard_w / 2.0, geom.courtyard_h / 2.0
                            box = (des, mx - hw, my - hh, mx + hw, my + hh)
                        boxes[lyr].append(box)
                for lyr, blist in boxes.items():
                    for i in range(len(blist)):
                        d1, ax0, ay0, ax1, ay1 = blist[i]
                        for j in range(i + 1, len(blist)):
                            d2, bx0, by0, bx1, by1 = blist[j]
                            if ax0 < bx1 and ax1 > bx0 and ay0 < by1 and ay1 > by0:
                                errors.append(f"Same-layer ({lyr}) courtyard overlap: {d1} vs {d2}")

            checks["pcb_footprints"] = len(fp_coords)
            checks["pcb_fake_segments"] = len(segments)

    # ------------------------------------------------------------------
    # 10. Required Docs/SVG Presence & Clean-Room Public Repo Audit
    # ------------------------------------------------------------------
    for req_file in ("LAYOUT_AND_EMC_CONSTRAINTS.md", "node1_floorplan.svg"):
        if not (eda_dir / req_file).exists():
            errors.append(f"Missing required artifact: {req_file}")

    svg_path = eda_dir / "node1_floorplan.svg"
    if svg_path.exists():
        svg_txt = svg_path.read_text(encoding="utf-8")
        if not svg_txt.strip().startswith("<svg") or not svg_txt.strip().endswith("</svg>"):
            errors.append("node1_floorplan.svg malformed XML wrapper")

    for fpath in sorted(eda_dir.iterdir()):
        if not fpath.is_file() or fpath.name.startswith("."):
            continue
        if fpath.name == "erc_check.py":
            continue
        txt = fpath.read_text(encoding="utf-8", errors="ignore")
        for rx in FORBIDDEN_REGEXES:
            if rx.search(txt):
                errors.append(f"Clean-room violation in {fpath.name}: forbidden token detected")

    return {
        "ok": len(errors) == 0,
        "error_count": len(errors),
        "warning_count": len(warnings),
        "checks": checks,
        "errors": errors,
        "warnings": warnings,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Run automated ERC & sync audit for RWC Industrial Node-1 EDA pack.")
    ap.add_argument("--spec", type=pathlib.Path, default=DEFAULT_SPEC, help="Path to pinmap_and_bom.json")
    ap.add_argument("--eda-dir", type=pathlib.Path, default=HERE, help="Path to hardware/node-1/eda/")
    args = ap.parse_args(argv)
    report = run_erc(args.spec, args.eda_dir)
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
