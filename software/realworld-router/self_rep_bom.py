#!/usr/bin/env python3
"""RealWorldClaw Self-Replication Closure Calculator (`rwrp.self_rep_report.v1`).

Empirical, first-principles engineering calculator answering:
  - How much of a daughter `Fab-0` CoreXY printer, `Filament-0` 24V PET pulltruder,
    `Mill-0` desktop mini-CNC, and `Node-0` smart servo controller can RealWorldClaw
    manufacture itself locally?
  - Exactly how many recycled 1.5L PET beverage bottles (at `22.0 g` usable 1.75 mm
    filament per bottle via `RWC Filament-0`) does each machine require?
  - What is the honest BOM payback vs commercial `$20/kg` filament spools and a
    commercial `$699` closed-ecosystem 3D printer?

Brutally honest by construction:
  - Reads real on-disk hardware specifications (`hardware/node-0/node0_spec.json`,
    `hardware/fab-0/fab0_spec.json`, `hardware/filament-0/filament0_spec.json`, and
    gracefully loads `hardware/mill-0/mill0_spec.json` when present or uses a verified
    built-in reference for `Mill-0`).
  - Explicitly enumerates irreducible outsourced commodities (motors, hardened linear
    rails, silicon MCUs, UL/CE SELV power supplies, fasteners, extrusions) and NEVER
    claims fake 100% self-replication.
  - Pure Python 3.12 stdlib, zero external dependencies, deterministic byte-for-byte JSON.
"""
from __future__ import annotations

import argparse
import copy
import json
import math
import pathlib
import sys
from collections import deque
from typing import Any

sys.dont_write_bytecode = True

HERE = pathlib.Path(__file__).resolve().parent
DEFAULT_REPO_ROOT = HERE.parents[1]

SELF_REP_REPORT_SCHEMA = "rwrp.self_rep_report.v1"
SELF_REP_CALCULATOR_VERSION = "1.0.0"

SUPPORTED_TARGETS = ("all", "node-0", "fab-0", "filament-0", "mill-0")
ALL_MACHINE_IDS = ("node-0", "fab-0", "filament-0", "mill-0")

# First-principles physical constants
PET_BOTTLE_VOLUME_L = 1.5
PET_USABLE_GRAMS_PER_BOTTLE = 22.0
DEFAULT_PET_PULL_MINUTES_PER_BOTTLE = 45.0
STRUCTURAL_PRINT_RATE_G_PER_HOUR = 19.0  # 0.4 mm nozzle, 0.2 mm layer, 4 walls, 40% gyroid

# Economic payback benchmark constants
COMMERCIAL_SPOOL_USD_PER_KG = 20.0
COMMERCIAL_CLOSED_PRINTER_USD = 699.0
DEFAULT_ELECTRICITY_USD_PER_KWH = 0.15
FILAMENT0_AVG_PULL_POWER_W = 65.0  # 24V 50W heater duty + NEMA-17 traction + fan + MCU

MATERIAL_DENSITY_G_CM3: dict[str, float] = {
    "PETG-CF": 1.29,
    "PETG": 1.27,
    "PET": 1.38,
    "PLA": 1.24,
    "ABS": 1.04,
    "ASA": 1.07,
}

# Verified watertight STL solid volumes (cm^3) from hardware/filament-0/compile_filament0_parts.py
FILAMENT0_CAD_SOLID_VOLUME_CM3: dict[str, float] = {
    "bottle_cutter_jig": 64.04,
    "nozzle_block_mount": 27.59,
    "diameter_sensor_housing": 22.86,
    "spool_winder_hub": 58.61,
}

# Verified empirical CAD bootstrap printable masses (g) for RWC Mill-0 structural parts (PETG-CF / PETG, 4-5 walls)
MILL0_BOOTSTRAP_PART_MASS_G: dict[str, float] = {
    "mill0_spindle_clamp_52mm": 44.0,
    "mill0_z_carrier_plate": 52.0,
    "mill0_gantry_side_plate": 110.0,
    "mill0_spoilboard_clamp": 11.5,
}

# Empirical outsourced hardware masses (g per BOM line total) grounded in commodity datasheets
FAB0_BOM_MASS_G: dict[str, float] = {
    "FAB0-BOM-01": 1768.0,  # 10x 340mm 2020 aluminum extrusion (~0.52 kg/m)
    "FAB0-BOM-02": 749.0,   # 4x 360mm 2020 aluminum extrusion (~0.52 kg/m)
    "FAB0-BOM-03": 720.0,   # 3x MGN12H 300mm hardened steel rail + block
    "FAB0-BOM-04": 1120.0,  # 4x NEMA-17 42x40mm stepper (~280g each)
    "FAB0-BOM-05": 85.0,    # RP2040/STM32 4-driver Klipper MCU board
    "FAB0-BOM-06": 45.0,    # Linux SBC host + microSD
    "FAB0-BOM-07": 760.0,   # 24V 350W LRS-350-24 enclosed SELV PSU
    "FAB0-BOM-08": 620.0,   # 220x220mm aluminum PCB heated bed + PEI plate
    "FAB0-BOM-09": 240.0,   # All-metal 24V direct-drive hotend + extruder + fans
    "FAB0-BOM-10": 120.0,   # GT2 6mm belt (4m) + 20T pulleys + idlers
    "FAB0-BOM-11": 490.0,   # T8x8 leadscrew + dual 8mm steel rods + LM8UU
    "FAB0-BOM-12": 45.0,    # XY endstops + Z bed leveling probe
    "FAB0-BOM-13": 55.0,    # Local USB UVC chamber camera
    "FAB0-BOM-14": 260.0,   # Fasteners, T-nuts, inserts, silicone wire, 15A fuse
}

FILAMENT0_BOM_MASS_G: dict[str, float] = {
    "BOM-01": 580.0,  # 24V 10A 240W enclosed SELV PSU
    "BOM-02": 25.0,   # RP2040 / ESP32-S3 controller dev board
    "BOM-03": 45.0,   # 24V 50W ceramic heater + 24V 4010 cooling fan
    "BOM-04": 35.0,   # 24V 30A opto-isolated MOSFET SSR
    "BOM-05": 10.0,   # 2x NTC 100K B3950 glass-bead thermistors
    "BOM-06": 55.0,   # Aluminum heater block + 1.55mm brass die + heatbreak
    "BOM-07": 290.0,  # NEMA-17 17HS4401 high-torque stepper
    "BOM-08": 10.0,   # TMC2209 stepper driver
    "BOM-09": 480.0,  # 2020 aluminum extrusion frame kit (2x300mm + 2x150mm + brackets)
    "BOM-10": 210.0,  # Bearings (608ZZ, MR63ZZ), M8 rod, utility blade, M3/M5 hardware
    "BOM-11": 35.0,   # Dual SS49E Hall sensors + ADS1115 + PTFE guide liner
    "BOM-12": 95.0,   # 10A fuse, 24V->5V buck, NC E-stop switch, silicone wire
}

MILL0_BOM_MASS_G: dict[str, float] = {
    "MILL0-BOM-01": 1420.0,  # 4x 2040 T-slot aluminum extrusions
    "MILL0-BOM-02": 520.0,   # 4x 2020 T-slot aluminum cross-braces
    "MILL0-BOM-03": 1150.0,  # MGN12H hardened steel linear rails (6 rails + 6 blocks)
    "MILL0-BOM-04": 660.0,   # 3x T8x4 anti-backlash leadscrews + couplers + bearing blocks
    "MILL0-BOM-05": 1080.0,  # 3x NEMA-17 42x48mm high-torque steppers (~360g each)
    "MILL0-BOM-06": 1250.0,  # 48V DC 400W 52mm BLDC ER11 spindle + driver
    "MILL0-BOM-07": 880.0,   # 48V 10A (480W) enclosed SELV PSU
    "MILL0-BOM-08": 420.0,   # 24V 6A (144W) enclosed SELV PSU
    "MILL0-BOM-09": 130.0,   # grblHAL 32-bit controller + 3x stepper drivers
    "MILL0-BOM-10": 220.0,   # NC mushroom E-stop + polycarbonate door interlock
    "MILL0-BOM-11": 65.0,    # 3x NC limit switches + G38.2 Z-probe touch plate
    "MILL0-BOM-12": 780.0,   # 12mm MDF T-slot spoilboard + fasteners + shielded cables
    "MILL0-BOM-13": 85.0,    # Carbide endmill & PCB isolation bit pack
}

CATEGORY_FALLBACK_MASS_G: dict[str, float] = {
    "frame": 350.0,
    "structure": 300.0,
    "motion": 250.0,
    "spindle": 900.0,
    "power": 500.0,
    "thermal": 200.0,
    "thermal_mechanical": 120.0,
    "extrusion": 200.0,
    "electronics": 80.0,
    "compute": 50.0,
    "sensor": 35.0,
    "sensors": 45.0,
    "vision": 55.0,
    "safety": 120.0,
    "workholding": 400.0,
    "tooling": 80.0,
    "mechanical": 150.0,
    "hardware": 200.0,
}

# Verified built-in fallback reference for RWC Mill-0 (used gracefully when hardware/mill-0/mill0_spec.json
# is not yet merged on disk; mirrors RWC Mill-0 v0.1.0 engineering specification).
MILL0_FALLBACK_SPEC: dict[str, Any] = {
    "schema": "rwc.mill_cnc_spec.v1",
    "machine_id": "RWC-MILL-0",
    "version": "0.1.0",
    "title": "RWC Mill-0 Open-Source 24V/48V Desktop PCB Isolation & 6061 Aluminum Mini-CNC",
    "work_envelope_mm": [180, 150, 65],
    "power_supply_v": 24,
    "spindle_max_voltage_v": 48,
    "firmware": "grblHAL",
    "safety_limits": {
        "max_spindle_rpm": 12000,
        "max_feed_mm_min": 1500,
        "max_voltage_v": 48,
        "logic_power_v": 24,
        "mains_ac_spindle_allowed": False,
    },
    "printable_or_machinable_parts": [
        {
            "artifact_id": "mill0_spindle_clamp_52mm",
            "filename": "mill0_spindle_clamp_52mm.stl",
            "display_name": "Split 52mm BLDC Spindle Clamp Block",
            "material": "6061-T6",
            "bootstrap_printable_material": "PETG-CF",
            "dimensions_mm": [74.0, 68.0, 26.0],
            "quantity_per_machine": 2,
        },
        {
            "artifact_id": "mill0_z_carrier_plate",
            "filename": "mill0_z_carrier_plate.stl",
            "display_name": "Z-Axis Carriage & Anti-Backlash Nut Plate",
            "material": "6061-T6",
            "bootstrap_printable_material": "PETG-CF",
            "dimensions_mm": [72.0, 90.0, 14.0],
            "quantity_per_machine": 1,
        },
        {
            "artifact_id": "mill0_gantry_side_plate",
            "filename": "mill0_gantry_side_plate.stl",
            "display_name": "Reinforced Triangular X-Gantry Upright Side Plate",
            "material": "6061-T6",
            "bootstrap_printable_material": "PETG-CF",
            "dimensions_mm": [110.0, 130.0, 14.0],
            "quantity_per_machine": 2,
        },
        {
            "artifact_id": "mill0_spoilboard_clamp",
            "filename": "mill0_spoilboard_clamp.stl",
            "display_name": "Low-Profile T-Slot Spoilboard Workholding Toe Clamp",
            "material": "PETG",
            "bootstrap_printable_material": "PETG",
            "dimensions_mm": [56.0, 22.0, 16.0],
            "quantity_per_machine": 4,
        },
    ],
    "bom": [
        {"item_id": "MILL0-BOM-01", "category": "frame", "part": "2040 T-Slot Aluminum Extrusion Kit", "quantity": 4, "unit_cost_usd": 8.0, "line_total_usd": 32.0},
        {"item_id": "MILL0-BOM-02", "category": "frame", "part": "2020 T-Slot Aluminum Cross-Braces", "quantity": 4, "unit_cost_usd": 3.5, "line_total_usd": 14.0},
        {"item_id": "MILL0-BOM-03", "category": "motion", "part": "MGN12H Linear Rails & Carriage Blocks Set (X, Y, Z)", "quantity": 1, "unit_cost_usd": 56.0, "line_total_usd": 56.0},
        {"item_id": "MILL0-BOM-04", "category": "motion", "part": "T8x4 Anti-Backlash Leadscrews, Couplers & Bearing Blocks", "quantity": 3, "unit_cost_usd": 10.0, "line_total_usd": 30.0},
        {"item_id": "MILL0-BOM-05", "category": "motion", "part": "NEMA-17 High-Torque Stepper Motor (42x48mm, 0.59 N*m)", "quantity": 3, "unit_cost_usd": 10.5, "line_total_usd": 31.5},
        {"item_id": "MILL0-BOM-06", "category": "spindle", "part": "48V DC 400W 52mm BLDC ER11 Spindle + Matching 48V ESC", "quantity": 1, "unit_cost_usd": 58.0, "line_total_usd": 58.0},
        {"item_id": "MILL0-BOM-07", "category": "power", "part": "48V DC 10A (480W) Enclosed SELV Power Supply (Spindle)", "quantity": 1, "unit_cost_usd": 24.0, "line_total_usd": 24.0},
        {"item_id": "MILL0-BOM-08", "category": "power", "part": "24V DC 6A (144W) Enclosed SELV Power Supply (Logic)", "quantity": 1, "unit_cost_usd": 13.5, "line_total_usd": 13.5},
        {"item_id": "MILL0-BOM-09", "category": "electronics", "part": "grblHAL 32-Bit Open CNC Controller + 3x Stepper Drivers", "quantity": 1, "unit_cost_usd": 24.0, "line_total_usd": 24.0},
        {"item_id": "MILL0-BOM-10", "category": "safety", "part": "Hardware NC E-STOP Switch + Door Interlock Microswitch", "quantity": 1, "unit_cost_usd": 8.5, "line_total_usd": 8.5},
        {"item_id": "MILL0-BOM-11", "category": "sensors", "part": "3x NC Limit Switches + G38.2 Tool-Length Z-Probe", "quantity": 1, "unit_cost_usd": 7.5, "line_total_usd": 7.5},
        {"item_id": "MILL0-BOM-12", "category": "workholding", "part": "12mm MDF T-Slot Spoilboard, Fasteners & Shielded Cables", "quantity": 1, "unit_cost_usd": 11.5, "line_total_usd": 11.5},
        {"item_id": "MILL0-BOM-13", "category": "tooling", "part": "Starter Carbide Endmill & PCB Isolation Bit Pack", "quantity": 1, "unit_cost_usd": 8.5, "line_total_usd": 8.5},
        {"item_id": "MILL0-BOM-14", "category": "structure", "part": "Structural Plates Bootstrap Allocation (PETG-CF or 6061-T6)", "quantity": 1, "unit_cost_usd": 10.0, "line_total_usd": 10.0},
    ],
    "bom_total_usd": 329.0,
}


def _read_json_safe(path: pathlib.Path) -> dict[str, Any]:
    if path.is_symlink():
        raise ValueError(f"Refusing to read spec through symlink: {path.name}")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"Spec file must contain a JSON object: {path.name}")
    return data


def _material_density(material_name: str) -> float:
    upper = str(material_name or "PETG").upper()
    for key, density in MATERIAL_DENSITY_G_CM3.items():
        if key in upper:
            return density
    return MATERIAL_DENSITY_G_CM3["PETG"]


def _estimate_print_minutes(mass_g: float, explicit_minutes: float | None = None) -> float:
    if explicit_minutes is not None and explicit_minutes > 0:
        return round(float(explicit_minutes), 2)
    return round((max(0.0, float(mass_g)) / STRUCTURAL_PRINT_RATE_G_PER_HOUR) * 60.0, 2)


def _pet_bottle_metrics(
    printable_mass_g: float,
    *,
    pet_grams_per_bottle: float,
    pull_minutes_per_bottle: float,
) -> tuple[float, int, float]:
    exact = round(printable_mass_g / pet_grams_per_bottle, 2)
    whole = int(math.ceil(printable_mass_g / pet_grams_per_bottle)) if printable_mass_g > 0 else 0
    pull_hours = round((exact * pull_minutes_per_bottle) / 60.0, 2)
    return exact, whole, pull_hours


def _bom_line_total(item: dict[str, Any]) -> float:
    if "line_total_usd" in item and item["line_total_usd"] is not None:
        return float(item["line_total_usd"])
    return float(item.get("quantity", 1)) * float(item.get("unit_cost_usd", 0.0))


def _load_node0_breakdown(
    repo_root: pathlib.Path,
    *,
    pet_grams_per_bottle: float,
    pull_minutes_per_bottle: float,
) -> dict[str, Any]:
    rel_path = "hardware/node-0/node0_spec.json"
    spec_path = repo_root / rel_path
    spec = _read_json_safe(spec_path)

    enclosure = spec.get("enclosure") or {}
    enc_qty = max(1, int(enclosure.get("quantity", 1)))
    enc_unit_mass_g = float(enclosure.get("estimated_mass_g", 24.5))
    printable_mass_g = round(enc_unit_mass_g * enc_qty, 2)
    print_minutes = _estimate_print_minutes(printable_mass_g)

    pcb = spec.get("controller_pcb") or {}
    pcb_bom = list(pcb.get("bom") or [])
    pcb_lot_qty = max(1, int(pcb.get("quantity", 5)))

    # Derive single-unit outsourced masses directly from consolidation_batch.sub_orders when present
    sub_orders = list((spec.get("consolidation_batch") or {}).get("sub_orders") or [])
    pcb_unit_mass_g = 19.0
    servo_mass_g = 78.0
    fastener_unit_mass_g = 20.0
    for sub in sub_orders:
        name_l = str(sub.get("name", "")).lower()
        mass_g = float(sub.get("mass_g", 0.0))
        if "pcb" in name_l and mass_g > 0:
            pcb_unit_mass_g = round(mass_g / pcb_lot_qty, 2)
        elif "servo" in name_l and mass_g > 0:
            servo_mass_g = round(mass_g, 2)
        elif "bearing" in name_l or "insert" in name_l:
            fastener_unit_mass_g = round(min(mass_g, 20.0), 2)

    cnc_bracket_mass_g = 65.0  # Matches compile_node0_bracket.py / NODE0_FULL_ASSEMBLY_PRESET
    outsourced_mass_g = round(pcb_unit_mass_g + servo_mass_g + fastener_unit_mass_g + cnc_bracket_mass_g, 2)
    total_mass_g = round(printable_mass_g + outsourced_mass_g, 2)

    # Single-unit discrete parts: 1 printed shell vs 29 SMT components + bare PCB + servo + bracket + hardware kit
    printable_part_count = enc_qty
    outsourced_part_count = len(pcb_bom) + 4
    total_part_count = printable_part_count + outsourced_part_count

    # Single-unit commercial BOM estimate (amortized PCB+SMT lot share + servo + 6061 bracket + hardware + filament)
    commercial_bom_usd = 43.0

    bottles_exact, bottles_ceil, pull_hours = _pet_bottle_metrics(
        printable_mass_g,
        pet_grams_per_bottle=pet_grams_per_bottle,
        pull_minutes_per_bottle=pull_minutes_per_bottle,
    )

    return {
        "machine_id": "node-0",
        "spec_id": str(spec.get("node_id", "RWC-NODE-0")),
        "title": str(spec.get("title", "RWC Node-0")),
        "spec_version": str(spec.get("version", "0.1.0")),
        "spec_source": "on_disk",
        "spec_path": rel_path,
        "voltage_envelope_v": float(spec.get("operating_voltage_v", 12.0)),
        "printable_unique_parts": 1,
        "printable_part_count": printable_part_count,
        "outsourced_part_count": outsourced_part_count,
        "printable_mass_g": printable_mass_g,
        "outsourced_mass_g": outsourced_mass_g,
        "total_mass_g": total_mass_g,
        "commercial_bom_usd": commercial_bom_usd,
        "closure_mass_pct": round((printable_mass_g / total_mass_g) * 100.0, 2),
        "closure_parts_pct": round((printable_part_count / total_part_count) * 100.0, 2),
        "pet_bottles_1_5l_exact": bottles_exact,
        "pet_bottles_1_5l": bottles_ceil,
        "estimated_print_hours": round(print_minutes / 60.0, 2),
        "filament0_pull_hours": pull_hours,
        "printable_parts": [
            {
                "part_id": "node0_enclosure_shell",
                "name": "Node-0 Calibrated Snap-Fit Enclosure Shell",
                "material": str(enclosure.get("material", "PLA")),
                "quantity": enc_qty,
                "unit_mass_g": round(enc_unit_mass_g, 2),
                "total_mass_g": printable_mass_g,
                "print_time_min": print_minutes,
            }
        ],
        "outsourced_critical_commodities": [
            {
                "category": "silicon_electronics",
                "item": f"ESP32-S3-WROOM-1, INA219, AS5600, CH224K + {len(pcb_bom)} SMT passives & 2-layer PCB",
                "reason_not_printable": "Semiconductor dies, MLCC passives, and plated-through-hole FR4 PCBA cannot be FDM printed.",
            },
            {
                "category": "motors_actuators",
                "item": "STS3215 12V Serial Bus Servo + Diametric Neodymium Magnet",
                "reason_not_printable": "Requires copper windings, precision metal gear train, rare-earth magnet, and internal MCU.",
            },
            {
                "category": "cnc_metal_stock",
                "item": "6061-T6 Aluminum Servo Mounting Bracket (65g raw billet / CNC)",
                "reason_not_printable": "High-stiffness aluminum bracket requires 6061-T6 billet (can be locally milled on RWC Mill-0 from stock).",
            },
            {
                "category": "fasteners_bearings",
                "item": "M2.5 Brass Heat-Set Inserts, SHCS Fasteners & 608-2RS Steel Bearing",
                "reason_not_printable": "Hardened steel bearing balls/races and threaded brass/steel fasteners require industrial metallurgy.",
            },
        ],
        "local_manufacturing_notes": (
            "Fab-0 prints the 24.5g enclosure shell; Mill-0 can additionally machine the 6061-T6 servo bracket and "
            "isolation-mill a prototype bare PCB, while SMT silicon ICs and the STS3215 servo remain outsourced."
        ),
    }


def _load_fab0_breakdown(
    repo_root: pathlib.Path,
    *,
    pet_grams_per_bottle: float,
    pull_minutes_per_bottle: float,
) -> tuple[dict[str, Any], float]:
    rel_path = "hardware/fab-0/fab0_spec.json"
    spec_path = repo_root / rel_path
    spec = _read_json_safe(spec_path)

    raw_parts = list(spec.get("printable_self_replication_parts") or [])
    printable_parts: list[dict[str, Any]] = []
    printable_mass_g = 0.0
    printable_part_count = 0
    total_print_min = 0.0

    for part in raw_parts:
        qty = max(1, int(part.get("quantity_per_printer", 1)))
        unit_mass = float(part.get("target_mass_g", 0.0))
        if unit_mass <= 0.0:
            dims = part.get("dimensions_mm") or [40.0, 40.0, 20.0]
            bbox_cm3 = (float(dims[0]) * float(dims[1]) * float(dims[2])) / 1000.0
            unit_mass = round(bbox_cm3 * 0.32 * _material_density(str(part.get("material", "PETG"))) * 0.65, 2)
        part_mass = round(unit_mass * qty, 2)
        explicit_min = part.get("print_time_min")
        part_print_min = _estimate_print_minutes(
            part_mass,
            explicit_minutes=(float(explicit_min) * qty) if explicit_min is not None else None,
        )
        printable_mass_g += part_mass
        printable_part_count += qty
        total_print_min += part_print_min
        printable_parts.append(
            {
                "part_id": str(part.get("artifact_id", part.get("part_id", "fab0_part"))),
                "name": str(part.get("display_name", part.get("title", "Fab-0 Part"))),
                "material": str(part.get("material", "PETG")),
                "quantity": qty,
                "unit_mass_g": round(unit_mass, 2),
                "total_mass_g": part_mass,
                "print_time_min": round(part_print_min, 2),
            }
        )

    printable_mass_g = round(printable_mass_g, 2)
    bom = list(spec.get("bom") or [])
    outsourced_mass_g = 0.0
    outsourced_part_count = 0
    filament_bom_line_usd = 0.0
    bom_sum_usd = 0.0

    for item in bom:
        line_usd = _bom_line_total(item)
        bom_sum_usd += line_usd
        cat = str(item.get("category", "")).strip().lower()
        if cat == "self_replication":
            filament_bom_line_usd += line_usd
            continue
        item_id = str(item.get("item_id", ""))
        qty = max(1, int(item.get("quantity", 1)))
        outsourced_part_count += qty
        outsourced_mass_g += FAB0_BOM_MASS_G.get(item_id, CATEGORY_FALLBACK_MASS_G.get(cat, 150.0))

    commercial_bom_usd = round(float(spec.get("bom_total_usd", bom_sum_usd)), 2)
    outsourced_mass_g = round(outsourced_mass_g, 2)
    total_mass_g = round(printable_mass_g + outsourced_mass_g, 2)
    total_part_count = printable_part_count + outsourced_part_count

    bottles_exact, bottles_ceil, pull_hours = _pet_bottle_metrics(
        printable_mass_g,
        pet_grams_per_bottle=pet_grams_per_bottle,
        pull_minutes_per_bottle=pull_minutes_per_bottle,
    )

    safety = spec.get("safety_limits") or {}
    voltage_v = float(safety.get("max_voltage_v", spec.get("power_supply_v", 24.0)))

    machine_report = {
        "machine_id": "fab-0",
        "spec_id": str(spec.get("printer_id", "RWC-FAB-0")),
        "title": str(spec.get("title", "RWC Fab-0")),
        "spec_version": str(spec.get("version", "0.1.0")),
        "spec_source": "on_disk",
        "spec_path": rel_path,
        "voltage_envelope_v": voltage_v,
        "printable_unique_parts": len(printable_parts),
        "printable_part_count": printable_part_count,
        "outsourced_part_count": outsourced_part_count,
        "printable_mass_g": printable_mass_g,
        "outsourced_mass_g": outsourced_mass_g,
        "total_mass_g": total_mass_g,
        "commercial_bom_usd": commercial_bom_usd,
        "closure_mass_pct": round((printable_mass_g / total_mass_g) * 100.0, 2),
        "closure_parts_pct": round((printable_part_count / total_part_count) * 100.0, 2),
        "pet_bottles_1_5l_exact": bottles_exact,
        "pet_bottles_1_5l": bottles_ceil,
        "estimated_print_hours": round(total_print_min / 60.0, 2),
        "filament0_pull_hours": pull_hours,
        "printable_parts": printable_parts,
        "outsourced_critical_commodities": [
            {
                "category": "frame_extrusions",
                "item": "14x 2020 Anodized 6063-T5 Aluminum Extrusions (340mm / 360mm)",
                "reason_not_printable": "Rigid straight frame beams carry CoreXY belt tension and thermal stability.",
            },
            {
                "category": "linear_motion_rails",
                "item": "3x MGN12H 300mm Hardened Steel Linear Rails, T8x8 Leadscrew & GT2 Fiberglass Belts",
                "reason_not_printable": "Precision ground steel raceways and fiberglass-core belts cannot be polymer-printed.",
            },
            {
                "category": "motors_actuators",
                "item": "4x NEMA-17 Stepper Motors (A, B, Z, Extruder)",
                "reason_not_printable": "Electromagnetic copper windings, silicon-steel laminations, and permanent-magnet rotors.",
            },
            {
                "category": "silicon_electronics",
                "item": "RP2040/STM32 Klipper MCU (4x TMC2209), Linux SBC Host, Endstops, Z-Probe & UVC Camera",
                "reason_not_printable": "Integrated circuits, stepper driver silicon, and optical sensors require fab-level lithography.",
            },
            {
                "category": "power_thermal",
                "item": "24V 350W UL/CE SELV PSU, 24V Heated Bed + PEI Plate & All-Metal 260C Direct-Drive Hotend",
                "reason_not_printable": "Safety-certified isolated switching PSU and 260C metallic thermal assemblies.",
            },
            {
                "category": "fasteners_hardware",
                "item": "M3/M5 SHCS Fasteners, 2020 T-Nuts, Voron M3x5x4 Brass Heat-Set Inserts, Silicone Wire & 15A Fuse",
                "reason_not_printable": "Threaded steel/brass hardware and certified overcurrent protection.",
            },
        ],
        "local_manufacturing_notes": (
            "Parent Fab-0 prints 100% of custom structural brackets, motor mounts, and carriages for daughter Fab-0 "
            "using PET filament pulltruded from waste 1.5L bottles on Filament-0; extrusions, rails, motors, PSU, "
            "hotend, and MCUs remain open commodity parts."
        ),
    }
    return machine_report, round(filament_bom_line_usd, 2)


def _load_filament0_breakdown(
    repo_root: pathlib.Path,
    *,
    pet_grams_per_bottle: float,
) -> tuple[dict[str, Any], float, float]:
    rel_path = "hardware/filament-0/filament0_spec.json"
    spec_path = repo_root / rel_path
    spec = _read_json_safe(spec_path)

    pull_mech = spec.get("pulltrusion_mechanics") or {}
    pull_minutes_per_bottle = float(
        pull_mech.get("estimated_bottle_1_5l_runtime_min", DEFAULT_PET_PULL_MINUTES_PER_BOTTLE)
    )

    raw_parts = list(spec.get("printable_parts") or [])
    printable_parts: list[dict[str, Any]] = []
    printable_mass_g = 0.0
    printable_part_count = 0
    total_print_min = 0.0

    for part in raw_parts:
        part_id = str(part.get("part_id", "filament0_part"))
        qty = max(1, int(part.get("quantity", 1)))
        mat = str(part.get("recommended_material", "PETG"))
        infill_pct = float(part.get("infill_pct", 30.0))
        effective_fill = 0.40 + 0.60 * (infill_pct / 100.0)

        if part.get("target_mass_g") or part.get("estimated_mass_g"):
            unit_mass = float(part.get("target_mass_g") or part.get("estimated_mass_g"))
        elif part_id in FILAMENT0_CAD_SOLID_VOLUME_CM3:
            unit_mass = round(FILAMENT0_CAD_SOLID_VOLUME_CM3[part_id] * _material_density(mat) * effective_fill, 2)
        else:
            dims = part.get("nominal_bounds_mm") or [60.0, 45.0, 25.0]
            bbox_cm3 = (float(dims[0]) * float(dims[1]) * float(dims[2])) / 1000.0
            unit_mass = round(bbox_cm3 * 0.35 * _material_density(mat) * effective_fill, 2)

        part_mass = round(unit_mass * qty, 2)
        part_print_min = _estimate_print_minutes(part_mass)
        printable_mass_g += part_mass
        printable_part_count += qty
        total_print_min += part_print_min
        printable_parts.append(
            {
                "part_id": part_id,
                "name": str(part.get("title", part_id)),
                "material": mat,
                "quantity": qty,
                "unit_mass_g": round(unit_mass, 2),
                "total_mass_g": part_mass,
                "print_time_min": round(part_print_min, 2),
            }
        )

    printable_mass_g = round(printable_mass_g, 2)
    bom = list(spec.get("bom") or [])
    base_bom_usd = 0.0
    auger_bom_usd = 0.0
    outsourced_mass_g = 0.0
    outsourced_part_count = 0

    for item in bom:
        line_usd = _bom_line_total(item)
        mod = str(item.get("module", "pet_bottle_pulltruder")).strip().lower()
        if mod == "pla_regrind_auger_upgrade":
            auger_bom_usd += line_usd
            continue
        base_bom_usd += line_usd
        item_id = str(item.get("item_id", ""))
        cat = str(item.get("category", "")).strip().lower()
        qty = max(1, int(item.get("quantity", 1)))
        outsourced_part_count += qty
        outsourced_mass_g += FILAMENT0_BOM_MASS_G.get(item_id, CATEGORY_FALLBACK_MASS_G.get(cat, 100.0))

    bom_summary = spec.get("bom_summary_usd") or {}
    commercial_bom_usd = round(float(bom_summary.get("base_pet_pulltruder_usd", base_bom_usd)), 2)
    auger_upgrade_usd = round(float(bom_summary.get("pla_regrind_auger_upgrade_usd", auger_bom_usd)), 2)
    combined_bom_usd = round(float(bom_summary.get("combined_system_usd", commercial_bom_usd + auger_upgrade_usd)), 2)

    outsourced_mass_g = round(outsourced_mass_g, 2)
    total_mass_g = round(printable_mass_g + outsourced_mass_g, 2)
    total_part_count = printable_part_count + outsourced_part_count

    bottles_exact, bottles_ceil, pull_hours = _pet_bottle_metrics(
        printable_mass_g,
        pet_grams_per_bottle=pet_grams_per_bottle,
        pull_minutes_per_bottle=pull_minutes_per_bottle,
    )

    machine_report = {
        "machine_id": "filament-0",
        "spec_id": str(spec.get("device_id", "RWC-FILAMENT-0")),
        "title": str(spec.get("title", "RWC Filament-0")),
        "spec_version": str(spec.get("version", "0.1.0")),
        "spec_source": "on_disk",
        "spec_path": rel_path,
        "voltage_envelope_v": float(spec.get("power_supply_v", 24.0)),
        "printable_unique_parts": len(printable_parts),
        "printable_part_count": printable_part_count,
        "outsourced_part_count": outsourced_part_count,
        "printable_mass_g": printable_mass_g,
        "outsourced_mass_g": outsourced_mass_g,
        "total_mass_g": total_mass_g,
        "commercial_bom_usd": commercial_bom_usd,
        "optional_auger_upgrade_usd": auger_upgrade_usd,
        "combined_bom_usd": combined_bom_usd,
        "closure_mass_pct": round((printable_mass_g / total_mass_g) * 100.0, 2),
        "closure_parts_pct": round((printable_part_count / total_part_count) * 100.0, 2),
        "pet_bottles_1_5l_exact": bottles_exact,
        "pet_bottles_1_5l": bottles_ceil,
        "estimated_print_hours": round(total_print_min / 60.0, 2),
        "filament0_pull_hours": pull_hours,
        "printable_parts": printable_parts,
        "outsourced_critical_commodities": [
            {
                "category": "power_thermal",
                "item": "24V 240W UL/CE SELV PSU, 24V 50W Ceramic Heater, 30A MOSFET SSR, 1.55mm Brass Die & Dual NTC 100K",
                "reason_not_printable": "245C brass pulltrusion die, ceramic heater, redundant thermistors, and isolated 24V PSU.",
            },
            {
                "category": "motors_actuators",
                "item": "NEMA-17 17HS4401 Traction Stepper Motor + TMC2209 Driver",
                "reason_not_printable": "High-torque geared traction spooler requires electromagnetic copper/iron motor and silicon driver.",
            },
            {
                "category": "silicon_electronics",
                "item": "RP2040/ESP32-S3 MCU, Dual SS49E Hall Sensors & 16-bit ADS1115 ADC",
                "reason_not_printable": "Closed-loop thermal PID and 0.01mm diameter metrology require precision analog/digital silicon.",
            },
            {
                "category": "frame_hardware",
                "item": "2020 Aluminum Extrusions, 608ZZ/MR63ZZ Bearings, M8 Rod, Utility Cutter Blade & NC E-STOP",
                "reason_not_printable": "Hardened steel blade edge, bearings, threaded rod, and certified physical NC E-STOP switch.",
            },
        ],
        "local_manufacturing_notes": (
            "Base 24V PET bottle pulltruder ($91.50 BOM) closes the polymer consumables loop at 22.0g usable 1.75mm PET "
            "per 1.5L bottle (~45 min/bottle); optional $94.50 PLA regrind auger upgrade extends recycling to failed prints."
        ),
    }
    return machine_report, pull_minutes_per_bottle, combined_bom_usd


def _load_mill0_breakdown(
    repo_root: pathlib.Path,
    *,
    pet_grams_per_bottle: float,
    pull_minutes_per_bottle: float,
) -> dict[str, Any]:
    rel_path = "hardware/mill-0/mill0_spec.json"
    spec_path = repo_root / rel_path
    if spec_path.exists():
        spec = _read_json_safe(spec_path)
        spec_source = "on_disk"
    else:
        spec = copy.deepcopy(MILL0_FALLBACK_SPEC)
        spec_source = "builtin_fallback"

    raw_parts = list(
        spec.get("printable_or_machinable_parts")
        or spec.get("printable_parts")
        or spec.get("printable_self_replication_parts")
        or []
    )
    printable_parts: list[dict[str, Any]] = []
    printable_mass_g = 0.0
    printable_part_count = 0
    total_print_min = 0.0

    for part in raw_parts:
        part_id = str(part.get("artifact_id") or part.get("part_id") or "mill0_part")
        qty = max(1, int(part.get("quantity_per_machine", part.get("quantity", 1))))
        mat = str(part.get("bootstrap_printable_material") or part.get("material") or "PETG-CF")

        if part.get("target_mass_g") or part.get("estimated_mass_g"):
            unit_mass = float(part.get("target_mass_g") or part.get("estimated_mass_g"))
        elif part_id in MILL0_BOOTSTRAP_PART_MASS_G:
            unit_mass = MILL0_BOOTSTRAP_PART_MASS_G[part_id]
        else:
            dims = part.get("dimensions_mm") or [70.0, 60.0, 16.0]
            bbox_cm3 = (float(dims[0]) * float(dims[1]) * float(dims[2])) / 1000.0
            unit_mass = round(bbox_cm3 * 0.38 * _material_density(mat) * 0.72, 2)

        part_mass = round(unit_mass * qty, 2)
        explicit_min = part.get("print_time_min")
        part_print_min = _estimate_print_minutes(
            part_mass,
            explicit_minutes=(float(explicit_min) * qty) if explicit_min is not None else None,
        )
        printable_mass_g += part_mass
        printable_part_count += qty
        total_print_min += part_print_min
        printable_parts.append(
            {
                "part_id": part_id,
                "name": str(part.get("display_name", part.get("title", part_id))),
                "material": mat,
                "upgrade_machined_material": str(part.get("material", "6061-T6")),
                "quantity": qty,
                "unit_mass_g": round(unit_mass, 2),
                "total_mass_g": part_mass,
                "print_time_min": round(part_print_min, 2),
            }
        )

    printable_mass_g = round(printable_mass_g, 2)
    bom = list(spec.get("bom") or [])
    outsourced_mass_g = 0.0
    outsourced_part_count = 0
    bom_sum_usd = 0.0

    for item in bom:
        line_usd = _bom_line_total(item)
        bom_sum_usd += line_usd
        item_id = str(item.get("item_id", ""))
        part_desc_l = str(item.get("part", "")).lower()
        cat = str(item.get("category", "")).strip().lower()
        # Exclude bootstrap structural plate/filament allocation line from outsourced mass to avoid double-counting
        if item_id == "MILL0-BOM-14" or (cat in ("structure", "self_replication") and "bootstrap" in part_desc_l):
            continue
        qty = max(1, int(item.get("quantity", 1)))
        outsourced_part_count += qty
        outsourced_mass_g += MILL0_BOM_MASS_G.get(item_id, CATEGORY_FALLBACK_MASS_G.get(cat, 250.0))

    commercial_bom_usd = round(float(spec.get("bom_total_usd", bom_sum_usd)), 2)
    outsourced_mass_g = round(outsourced_mass_g, 2)
    total_mass_g = round(printable_mass_g + outsourced_mass_g, 2)
    total_part_count = printable_part_count + outsourced_part_count

    bottles_exact, bottles_ceil, pull_hours = _pet_bottle_metrics(
        printable_mass_g,
        pet_grams_per_bottle=pet_grams_per_bottle,
        pull_minutes_per_bottle=pull_minutes_per_bottle,
    )

    safety = spec.get("safety_limits") or {}
    voltage_v = float(safety.get("max_voltage_v", spec.get("spindle_max_voltage_v", 48.0)))

    return {
        "machine_id": "mill-0",
        "spec_id": str(spec.get("machine_id", "RWC-MILL-0")),
        "title": str(spec.get("title", "RWC Mill-0")),
        "spec_version": str(spec.get("version", "0.1.0")),
        "spec_source": spec_source,
        "spec_path": rel_path,
        "voltage_envelope_v": voltage_v,
        "printable_unique_parts": len(printable_parts),
        "printable_part_count": printable_part_count,
        "outsourced_part_count": outsourced_part_count,
        "printable_mass_g": printable_mass_g,
        "outsourced_mass_g": outsourced_mass_g,
        "total_mass_g": total_mass_g,
        "commercial_bom_usd": commercial_bom_usd,
        "closure_mass_pct": round((printable_mass_g / total_mass_g) * 100.0, 2),
        "closure_parts_pct": round((printable_part_count / total_part_count) * 100.0, 2),
        "pet_bottles_1_5l_exact": bottles_exact,
        "pet_bottles_1_5l": bottles_ceil,
        "estimated_print_hours": round(total_print_min / 60.0, 2),
        "filament0_pull_hours": pull_hours,
        "printable_parts": printable_parts,
        "outsourced_critical_commodities": [
            {
                "category": "spindle_tooling",
                "item": "48V DC 400W 52mm BLDC ER11 Spindle + ESC & Solid Carbide Endmill/PCB Bit Pack",
                "reason_not_printable": "High-RPM precision ER11 spindle bearings, BLDC stator, and tungsten-carbide cutting edges.",
            },
            {
                "category": "linear_motion_rails",
                "item": "6x MGN12H Hardened Steel Linear Rails + 3x T8x4 Anti-Backlash Leadscrews",
                "reason_not_printable": "Cutting forces in aluminum require hardened steel rails and precision-rolled leadscrews.",
            },
            {
                "category": "motors_actuators",
                "item": "3x NEMA-17 42x48mm High-Torque Stepper Motors (0.59 N*m)",
                "reason_not_printable": "Electromagnetic stepper actuators cannot be locally printed or milled.",
            },
            {
                "category": "frame_workholding",
                "item": "2040/2020 Anodized Aluminum Extrusions & 12mm MDF T-Slot Spoilboard + Hardware",
                "reason_not_printable": "Rigid extruded aluminum gantry frame and T-track deck.",
            },
            {
                "category": "power_safety_electronics",
                "item": "48V 480W + 24V 144W UL/CE SELV PSUs, grblHAL 32-Bit Controller, NC E-STOP & Door Interlock",
                "reason_not_printable": "Safety-certified isolated PSUs, grblHAL MCU/drivers, and physical safety switches.",
            },
        ],
        "local_manufacturing_notes": (
            "Fab-0 prints Mill-0's 406g bootstrap structural plates (PETG-CF recommended for rigidity; annealed PET "
            "usable for light PCB isolation bootstrap), after which Mill-0 can self-machine 6061-T6 upgrade plates "
            "and mill prototype PCBs & brackets for Node-0."
        ),
    }


def verify_dag_acyclic(dag: dict[str, Any]) -> dict[str, Any]:
    """Verify manufacturing dependency DAG acyclicity via Kahn's topological sort."""
    nodes = [str(n["id"]) for n in (dag.get("nodes") or [])]
    node_set = set(nodes)
    edges = list(dag.get("edges") or [])

    in_degree: dict[str, int] = {nid: 0 for nid in nodes}
    adj: dict[str, list[str]] = {nid: [] for nid in nodes}
    for edge in edges:
        src = str(edge["from"])
        dst = str(edge["to"])
        if src not in node_set or dst not in node_set:
            raise ValueError(f"DAG edge references unknown node: {src!r} -> {dst!r}")
        adj[src].append(dst)
        in_degree[dst] += 1

    queue: deque[str] = deque(sorted(nid for nid, deg in in_degree.items() if deg == 0))
    order: list[str] = []
    while queue:
        curr = queue.popleft()
        order.append(curr)
        for nxt in sorted(adj[curr]):
            in_degree[nxt] -= 1
            if in_degree[nxt] == 0:
                queue.append(nxt)

    acyclic = len(order) == len(nodes)
    return {
        "acyclic": acyclic,
        "node_count": len(nodes),
        "edge_count": len(edges),
        "topological_order": order if acyclic else [],
    }


def build_dependency_dag(
    machines: dict[str, dict[str, Any]],
    *,
    pet_grams_per_bottle: float,
) -> dict[str, Any]:
    """Build the strictly acyclic cross-machine generational manufacturing DAG."""
    fab0 = machines["fab-0"]
    fil0 = machines["filament-0"]
    mill0 = machines["mill-0"]
    node0 = machines["node-0"]

    nodes = [
        {
            "id": "pet_waste_bottles",
            "kind": "feedstock",
            "label": "Post-Consumer 1.5L PET Beverage Bottles",
            "role": f"Waste polymer feedstock ({pet_grams_per_bottle:g}g usable 1.75mm filament per bottle)",
        },
        {
            "id": "commodity_hardware_supply",
            "kind": "external_commodity",
            "label": "Irreducible Open Commodity Supply",
            "role": "Steppers, MGN12H rails, 2020/2040 extrusions, 24V/48V SELV PSUs, silicon MCUs, fasteners",
        },
        {
            "id": "filament-0",
            "kind": "seed_machine",
            "label": "RWC Filament-0 (Seed 24V Pulltruder)",
            "role": "Pulltrudes spiral-cut 1.5L PET bottles into 1.75mm +/- 0.05mm filament",
        },
        {
            "id": "fab-0",
            "kind": "seed_machine",
            "label": "RWC Fab-0 (Seed CoreXY 3D Printer)",
            "role": "Consumes 1.75mm PET/PETG filament to print structural organs for daughter machines",
        },
        {
            "id": "mill-0",
            "kind": "seed_or_daughter_machine",
            "label": "RWC Mill-0 (Open grblHAL Mini-CNC)",
            "role": "Mills prototype PCBs, 6061-T6 servo brackets, and daughter Mill-0 metal plates",
        },
        {
            "id": "fab-0-daughter",
            "kind": "daughter_machine",
            "label": "Daughter RWC Fab-0 Printer",
            "role": f"Receives {fab0['printable_part_count']} printed structural pieces ({fab0['printable_mass_g']}g)",
        },
        {
            "id": "filament-0-daughter",
            "kind": "daughter_machine",
            "label": "Daughter RWC Filament-0 Pulltruder",
            "role": f"Receives {fil0['printable_part_count']} printed structural parts ({fil0['printable_mass_g']}g)",
        },
        {
            "id": "mill-0-daughter",
            "kind": "daughter_machine",
            "label": "Daughter RWC Mill-0 Upgraded Metal CNC",
            "role": "Receives 6061-T6 structural plates milled by seed Mill-0 from aluminum stock",
        },
        {
            "id": "node-0",
            "kind": "target_organ_node",
            "label": "RWC Node-0 Smart Servo & Telemetry Module",
            "role": f"Printed shell ({node0['printable_mass_g']}g) + Mill-0 bracket/proto-PCB + outsourced servo/ICs",
        },
    ]

    edges = [
        {
            "from": "pet_waste_bottles",
            "to": "filament-0",
            "relation": "supplies_raw_pet_ribbons",
            "detail": f"Spiral-cut 8.5-10.0mm PET ribbons yielding {pet_grams_per_bottle:g}g/bottle",
        },
        {
            "from": "commodity_hardware_supply",
            "to": "filament-0",
            "relation": "supplies_irreducible_commodities",
            "detail": f"{fil0['outsourced_mass_g']}g outsourced hardware (${fil0['commercial_bom_usd']:.2f} BOM)",
        },
        {
            "from": "commodity_hardware_supply",
            "to": "fab-0",
            "relation": "supplies_irreducible_commodities",
            "detail": f"{fab0['outsourced_mass_g']}g rails/motors/extrusions/PSU/MCU",
        },
        {
            "from": "commodity_hardware_supply",
            "to": "mill-0",
            "relation": "supplies_irreducible_commodities",
            "detail": f"{mill0['outsourced_mass_g']}g 48V BLDC spindle/rails/leadscrews/grblHAL",
        },
        {
            "from": "commodity_hardware_supply",
            "to": "node-0",
            "relation": "supplies_irreducible_commodities",
            "detail": "ESP32-S3/INA219/AS5600 silicon, STS3215 bus servo, 6061 stock & fasteners",
        },
        {
            "from": "filament-0",
            "to": "fab-0",
            "relation": "supplies_1_75mm_pet_filament",
            "detail": f"Supplies closed-loop 1.75mm PET filament ({pet_grams_per_bottle:g}g per 1.5L bottle)",
        },
        {
            "from": "fab-0",
            "to": "fab-0-daughter",
            "relation": "prints_structural_organs",
            "detail": (
                f"Prints {fab0['printable_part_count']} organs ({fab0['printable_mass_g']}g, "
                f"{fab0['pet_bottles_1_5l']} PET bottles, {fab0['estimated_print_hours']}h)"
            ),
        },
        {
            "from": "fab-0",
            "to": "filament-0-daughter",
            "relation": "prints_structural_organs",
            "detail": (
                f"Prints {fil0['printable_part_count']} organs ({fil0['printable_mass_g']}g, "
                f"{fil0['pet_bottles_1_5l']} PET bottles, {fil0['estimated_print_hours']}h)"
            ),
        },
        {
            "from": "fab-0",
            "to": "mill-0",
            "relation": "prints_bootstrap_structural_organs",
            "detail": (
                f"Prints {mill0['printable_part_count']} bootstrap plates/clamps ({mill0['printable_mass_g']}g, "
                f"{mill0['pet_bottles_1_5l']} PET bottles eq.)"
            ),
        },
        {
            "from": "fab-0",
            "to": "node-0",
            "relation": "prints_enclosure_shell",
            "detail": (
                f"Prints calibrated enclosure ({node0['printable_mass_g']}g, "
                f"{node0['pet_bottles_1_5l']} PET bottles, {node0['estimated_print_hours']}h)"
            ),
        },
        {
            "from": "mill-0",
            "to": "node-0",
            "relation": "mills_prototype_pcb_and_6061_bracket",
            "detail": "Isolation-mills 54x38mm prototype PCB and machines 64x46x28mm 6061-T6 servo bracket",
        },
        {
            "from": "mill-0",
            "to": "mill-0-daughter",
            "relation": "mills_6061_t6_upgrade_plates",
            "detail": "Self-machines 6061-T6 spindle clamps, Z-carrier, and gantry side plates for daughter Mill-0",
        },
    ]

    dag: dict[str, Any] = {"nodes": nodes, "edges": edges}
    check = verify_dag_acyclic(dag)
    dag.update(check)
    return dag


def _compute_payback_analysis(
    machines: dict[str, dict[str, Any]],
    *,
    selected_printable_mass_g: float,
    fab0_filament_bom_line_usd: float,
    filament0_combined_bom_usd: float,
    pet_grams_per_bottle: float,
    pull_minutes_per_bottle: float,
    commercial_spool_usd_per_kg: float,
    commercial_closed_printer_usd: float,
    electricity_usd_per_kwh: float,
) -> dict[str, Any]:
    fil0_base_bom = float(machines["filament-0"]["commercial_bom_usd"])
    fab0_bom = float(machines["fab-0"]["commercial_bom_usd"])
    mill0_bom = float(machines["mill-0"]["commercial_bom_usd"])

    # Electricity cost to pulltrude 1 kg of 1.75 mm PET filament on Filament-0
    bottles_per_kg = 1000.0 / pet_grams_per_bottle
    pull_hours_per_kg = (bottles_per_kg * pull_minutes_per_bottle) / 60.0
    kwh_per_kg = (FILAMENT0_AVG_PULL_POWER_W / 1000.0) * pull_hours_per_kg
    electricity_usd_per_kg = round(kwh_per_kg * electricity_usd_per_kwh, 2)
    net_savings_per_kg_usd = round(max(0.01, commercial_spool_usd_per_kg - electricity_usd_per_kg), 2)

    gross_breakeven_kg = round(fil0_base_bom / commercial_spool_usd_per_kg, 2)
    net_breakeven_kg = round(fil0_base_bom / net_savings_per_kg_usd, 2)
    breakeven_bottles_net = int(math.ceil((net_breakeven_kg * 1000.0) / pet_grams_per_bottle))
    combined_breakeven_kg = round(filament0_combined_bom_usd / net_savings_per_kg_usd, 2)

    target_filament_savings_usd = round((selected_printable_mass_g / 1000.0) * net_savings_per_kg_usd, 2)

    # Fab-0 vs commercial $699 closed printer
    fab0_upfront_savings_usd = round(commercial_closed_printer_usd - fab0_bom, 2)
    fab0_savings_pct = round((fab0_upfront_savings_usd / commercial_closed_printer_usd) * 100.0, 2)

    daughter_fab0_mass_kg = float(machines["fab-0"]["printable_mass_g"]) / 1000.0
    daughter_fab0_electricity_usd = round(daughter_fab0_mass_kg * electricity_usd_per_kg, 2)
    daughter_fab0_bom_usd = round(fab0_bom - fab0_filament_bom_line_usd + daughter_fab0_electricity_usd, 2)
    daughter_fab0_savings_vs_commercial_usd = round(commercial_closed_printer_usd - daughter_fab0_bom_usd, 2)

    fab0_plus_filament0_bom_usd = round(fab0_bom + fil0_base_bom, 2)
    trinity_seed_bom_usd = round(fab0_bom + fil0_base_bom + mill0_bom, 2)

    printers_to_payback_fab0_plus_fil0 = (
        1
        if fab0_plus_filament0_bom_usd <= commercial_closed_printer_usd
        else int(math.ceil(fab0_plus_filament0_bom_usd / max(1.0, daughter_fab0_savings_vs_commercial_usd)))
    )
    daughters_to_recover_trinity = int(
        math.ceil(trinity_seed_bom_usd / max(1.0, daughter_fab0_savings_vs_commercial_usd))
    )

    return {
        "vs_commercial_spool": {
            "commercial_spool_usd_per_kg": round(commercial_spool_usd_per_kg, 2),
            "filament0_base_bom_usd": round(fil0_base_bom, 2),
            "filament0_combined_with_auger_bom_usd": round(filament0_combined_bom_usd, 2),
            "estimated_electricity_usd_per_kg": electricity_usd_per_kg,
            "net_savings_per_kg_usd": net_savings_per_kg_usd,
            "gross_breakeven_kg": gross_breakeven_kg,
            "net_breakeven_kg": net_breakeven_kg,
            "breakeven_1kg_spools_ceil": int(math.ceil(net_breakeven_kg)),
            "breakeven_pet_bottles_1_5l": breakeven_bottles_net,
            "combined_with_auger_net_breakeven_kg": combined_breakeven_kg,
            "selected_target_filament_savings_usd": target_filament_savings_usd,
        },
        "vs_commercial_closed_printer": {
            "commercial_closed_printer_usd": round(commercial_closed_printer_usd, 2),
            "fab0_bom_usd": round(fab0_bom, 2),
            "fab0_upfront_savings_usd": fab0_upfront_savings_usd,
            "fab0_savings_pct": fab0_savings_pct,
            "daughter_fab0_bom_with_recycled_pet_usd": daughter_fab0_bom_usd,
            "daughter_fab0_savings_vs_commercial_usd": daughter_fab0_savings_vs_commercial_usd,
            "fab0_plus_filament0_bom_usd": fab0_plus_filament0_bom_usd,
            "fab0_plus_filament0_net_savings_unit_1_usd": round(
                commercial_closed_printer_usd - fab0_plus_filament0_bom_usd, 2
            ),
            "printers_to_payback_fab0_plus_filament0": printers_to_payback_fab0_plus_fil0,
        },
        "workshop_trinity_summary": {
            "trinity_machines": ["fab-0", "filament-0", "mill-0"],
            "trinity_seed_bom_usd": trinity_seed_bom_usd,
            "delta_vs_single_commercial_printer_usd": round(
                commercial_closed_printer_usd - trinity_seed_bom_usd, 2
            ),
            "trinity_cheaper_than_single_commercial_printer": trinity_seed_bom_usd < commercial_closed_printer_usd,
            "daughter_fab0_units_to_recover_trinity_bom": daughters_to_recover_trinity,
        },
        "honesty_caveats": [
            "BOM payback excludes human assembly/tuning labor hours, regional shipping/customs tariffs, and failed print scrap.",
            "Post-consumer PET bottle filament has lower glass-transition consistency than virgin PETG-CF; critical Mill-0 plates should be upgraded to 6061-T6 aluminum once Mill-0 is operational.",
            "No machine achieves 100% physical self-replication: motors, hardened rails, silicon MCUs, UL/CE SELV PSUs, and fasteners always remain commodity inputs.",
        ],
    }


def compute_self_replication_report(
    *,
    target: str = "all",
    repo_root: pathlib.Path | str | None = None,
    pet_grams_per_bottle: float = PET_USABLE_GRAMS_PER_BOTTLE,
    commercial_spool_usd_per_kg: float = COMMERCIAL_SPOOL_USD_PER_KG,
    commercial_closed_printer_usd: float = COMMERCIAL_CLOSED_PRINTER_USD,
    electricity_usd_per_kwh: float = DEFAULT_ELECTRICITY_USD_PER_KWH,
) -> dict[str, Any]:
    """Compute the deterministic `rwrp.self_rep_report.v1` engineering closure & payback report."""
    norm_target = str(target or "all").strip().lower()
    if norm_target not in SUPPORTED_TARGETS:
        raise ValueError(f"target must be one of {SUPPORTED_TARGETS}, got {target!r}")
    if pet_grams_per_bottle <= 0 or not math.isfinite(pet_grams_per_bottle):
        raise ValueError("pet_grams_per_bottle must be a positive finite number")
    if commercial_spool_usd_per_kg <= 0 or not math.isfinite(commercial_spool_usd_per_kg):
        raise ValueError("commercial_spool_usd_per_kg must be a positive finite number")
    if commercial_closed_printer_usd <= 0 or not math.isfinite(commercial_closed_printer_usd):
        raise ValueError("commercial_closed_printer_usd must be a positive finite number")
    if electricity_usd_per_kwh < 0 or not math.isfinite(electricity_usd_per_kwh):
        raise ValueError("electricity_usd_per_kwh must be a non-negative finite number")

    root = pathlib.Path(repo_root).resolve() if repo_root is not None else DEFAULT_REPO_ROOT

    fil0_machine, pull_minutes_per_bottle, fil0_combined_bom_usd = _load_filament0_breakdown(
        root,
        pet_grams_per_bottle=pet_grams_per_bottle,
    )
    node0_machine = _load_node0_breakdown(
        root,
        pet_grams_per_bottle=pet_grams_per_bottle,
        pull_minutes_per_bottle=pull_minutes_per_bottle,
    )
    fab0_machine, fab0_filament_bom_line_usd = _load_fab0_breakdown(
        root,
        pet_grams_per_bottle=pet_grams_per_bottle,
        pull_minutes_per_bottle=pull_minutes_per_bottle,
    )
    mill0_machine = _load_mill0_breakdown(
        root,
        pet_grams_per_bottle=pet_grams_per_bottle,
        pull_minutes_per_bottle=pull_minutes_per_bottle,
    )

    all_machines: dict[str, dict[str, Any]] = {
        "node-0": node0_machine,
        "fab-0": fab0_machine,
        "filament-0": fil0_machine,
        "mill-0": mill0_machine,
    }

    selected_ids = list(ALL_MACHINE_IDS) if norm_target == "all" else [norm_target]
    selected_machines = {mid: all_machines[mid] for mid in selected_ids}

    total_printable_unique = sum(int(m["printable_unique_parts"]) for m in selected_machines.values())
    total_printable_instances = sum(int(m["printable_part_count"]) for m in selected_machines.values())
    total_outsourced_instances = sum(int(m["outsourced_part_count"]) for m in selected_machines.values())
    total_printable_mass_g = round(sum(float(m["printable_mass_g"]) for m in selected_machines.values()), 2)
    total_outsourced_mass_g = round(sum(float(m["outsourced_mass_g"]) for m in selected_machines.values()), 2)
    total_mass_g = round(total_printable_mass_g + total_outsourced_mass_g, 2)
    total_bom_usd = round(sum(float(m["commercial_bom_usd"]) for m in selected_machines.values()), 2)
    total_print_hours = round(sum(float(m["estimated_print_hours"]) for m in selected_machines.values()), 2)

    total_bottles_exact, total_bottles_ceil, total_pull_hours = _pet_bottle_metrics(
        total_printable_mass_g,
        pet_grams_per_bottle=pet_grams_per_bottle,
        pull_minutes_per_bottle=pull_minutes_per_bottle,
    )

    closure_mass_pct = round((total_printable_mass_g / total_mass_g) * 100.0, 2) if total_mass_g > 0 else 0.0
    total_instances = total_printable_instances + total_outsourced_instances
    closure_parts_pct = round((total_printable_instances / total_instances) * 100.0, 2) if total_instances > 0 else 0.0

    dag = build_dependency_dag(all_machines, pet_grams_per_bottle=pet_grams_per_bottle)
    payback = _compute_payback_analysis(
        all_machines,
        selected_printable_mass_g=total_printable_mass_g,
        fab0_filament_bom_line_usd=fab0_filament_bom_line_usd,
        filament0_combined_bom_usd=fil0_combined_bom_usd,
        pet_grams_per_bottle=pet_grams_per_bottle,
        pull_minutes_per_bottle=pull_minutes_per_bottle,
        commercial_spool_usd_per_kg=commercial_spool_usd_per_kg,
        commercial_closed_printer_usd=commercial_closed_printer_usd,
        electricity_usd_per_kwh=electricity_usd_per_kwh,
    )

    return {
        "ok": True,
        "schema": SELF_REP_REPORT_SCHEMA,
        "version": SELF_REP_CALCULATOR_VERSION,
        "target": norm_target,
        "assumptions": {
            "pet_bottle_size_liters": PET_BOTTLE_VOLUME_L,
            "pet_usable_grams_per_bottle": round(float(pet_grams_per_bottle), 2),
            "pet_bottle_pull_minutes": round(float(pull_minutes_per_bottle), 2),
            "structural_print_rate_g_per_hour": STRUCTURAL_PRINT_RATE_G_PER_HOUR,
            "commercial_spool_usd_per_kg": round(float(commercial_spool_usd_per_kg), 2),
            "commercial_closed_printer_usd": round(float(commercial_closed_printer_usd), 2),
            "electricity_usd_per_kwh": round(float(electricity_usd_per_kwh), 4),
            "filament0_avg_power_w": FILAMENT0_AVG_PULL_POWER_W,
            "max_dc_safety_voltage_v": 48.0,
        },
        "summary": {
            "machine_count": len(selected_ids),
            "machines_included": selected_ids,
            "total_printable_unique_parts": total_printable_unique,
            "total_printable_part_instances": total_printable_instances,
            "total_outsourced_part_instances": total_outsourced_instances,
            "total_printable_mass_g": total_printable_mass_g,
            "total_outsourced_mass_g": total_outsourced_mass_g,
            "total_machine_mass_g": total_mass_g,
            "closure_mass_pct": closure_mass_pct,
            "closure_parts_pct": closure_parts_pct,
            "total_commercial_bom_usd": total_bom_usd,
            "total_pet_bottles_1_5l_exact": total_bottles_exact,
            "total_pet_bottles_1_5l": total_bottles_ceil,
            "total_estimated_print_hours": total_print_hours,
            "total_filament0_pull_hours": total_pull_hours,
        },
        "machines": selected_machines,
        "dependency_dag": dag,
        "payback_analysis": payback,
    }


def format_self_rep_summary(report: dict[str, Any]) -> str:
    """Format a compact, honest human-readable terminal summary of a self-rep report."""
    s = report["summary"]
    p_spool = report["payback_analysis"]["vs_commercial_spool"]
    p_print = report["payback_analysis"]["vs_commercial_closed_printer"]
    p_trin = report["payback_analysis"]["workshop_trinity_summary"]

    lines = [
        f"RealWorldClaw Self-Replication Closure Report ({report['schema']}) — target={report['target']}",
        "-" * 88,
        f"{'Machine':<12} {'Src':<8} {'Print#':>6} {'Mass(g)':>8} {'BOM($)':>8} {'Mass%':>7} {'Part%':>7} {'PET(1.5L)':>10} {'Print(h)':>8}",
    ]
    for mid, m in report["machines"].items():
        src = "disk" if m["spec_source"] == "on_disk" else "fallback"
        lines.append(
            f"{mid:<12} {src:<8} {m['printable_part_count']:>6d} {m['printable_mass_g']:>8.1f} "
            f"{m['commercial_bom_usd']:>8.2f} {m['closure_mass_pct']:>6.2f}% {m['closure_parts_pct']:>6.2f}% "
            f"{m['pet_bottles_1_5l']:>4d} ({m['pet_bottles_1_5l_exact']:>4.1f}) {m['estimated_print_hours']:>8.2f}"
        )
    lines.extend(
        [
            "-" * 88,
            f"TOTAL ({s['machine_count']} machines): printable={s['total_printable_mass_g']:.1f}g / "
            f"{s['total_machine_mass_g']:.1f}g ({s['closure_mass_pct']:.2f}% mass, {s['closure_parts_pct']:.2f}% parts), "
            f"BOM=${s['total_commercial_bom_usd']:.2f}, PET={s['total_pet_bottles_1_5l']} bottles "
            f"({s['total_pet_bottles_1_5l_exact']:.2f} exact), print={s['total_estimated_print_hours']:.2f}h",
            f"Payback vs ${p_spool['commercial_spool_usd_per_kg']:.0f}/kg spool: Filament-0 breaks even at "
            f"{p_spool['net_breakeven_kg']:.2f}kg (~{p_spool['breakeven_pet_bottles_1_5l']} PET bottles, "
            f"net ${p_spool['net_savings_per_kg_usd']:.2f}/kg after ${p_spool['estimated_electricity_usd_per_kg']:.2f}/kg power)",
            f"Payback vs ${p_print['commercial_closed_printer_usd']:.0f} closed printer: Fab-0 BOM=${p_print['fab0_bom_usd']:.2f} "
            f"(saves ${p_print['fab0_upfront_savings_usd']:.2f} / {p_print['fab0_savings_pct']:.1f}%); "
            f"Full 3-machine Trinity BOM=${p_trin['trinity_seed_bom_usd']:.2f}",
            f"Dependency DAG: acyclic={report['dependency_dag']['acyclic']} "
            f"({report['dependency_dag']['node_count']} nodes, {report['dependency_dag']['edge_count']} edges)",
        ]
    )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="RealWorldClaw Self-Replication Closure & Payback Calculator (rwrp.self_rep_report.v1)."
    )
    parser.add_argument("--target", default="all", choices=SUPPORTED_TARGETS, help="Machine target or 'all'")
    parser.add_argument(
        "--pet-grams-per-bottle",
        type=float,
        default=PET_USABLE_GRAMS_PER_BOTTLE,
        help="Usable 1.75mm PET filament grams per 1.5L beverage bottle (default: 22.0)",
    )
    parser.add_argument(
        "--spool-usd-per-kg",
        type=float,
        default=COMMERCIAL_SPOOL_USD_PER_KG,
        help="Benchmark commercial filament spool price in USD/kg (default: 20.0)",
    )
    parser.add_argument(
        "--commercial-printer-usd",
        type=float,
        default=COMMERCIAL_CLOSED_PRINTER_USD,
        help="Benchmark commercial closed 3D printer price in USD (default: 699.0)",
    )
    parser.add_argument("--repo-root", type=pathlib.Path, default=None, help="Optional repository root override")
    parser.add_argument("--json", dest="as_json", action="store_true", help="Emit strict deterministic JSON report")
    args = parser.parse_args(argv)

    report = compute_self_replication_report(
        target=args.target,
        repo_root=args.repo_root,
        pet_grams_per_bottle=args.pet_grams_per_bottle,
        commercial_spool_usd_per_kg=args.spool_usd_per_kg,
        commercial_closed_printer_usd=args.commercial_printer_usd,
    )
    if args.as_json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print(format_self_rep_summary(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
