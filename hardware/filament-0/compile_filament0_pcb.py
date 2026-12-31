#!/usr/bin/env python3
"""Pure-stdlib 2-Layer 24V Controller PCB Gerber (RS-274X) + Excellon Drill + JLC BOM/CPL Compiler for RWC Filament-0.

Compiles a factory-uploadable JLCPCB Economic PCBA (100% single-sided Top-only) manufacturing pack
for `RWC Filament-0` (24V DC PET bottle pulltruder & scrap PLA filament extruder) with zero external
KiCad/EDA dependencies:
  - Standard RS-274X Gerber X2 files (`%FSLAX46Y46*%`, `%MOMM*%`, `%TF.FileFunction,...*%`):
      * `rwc_filament0-F_Cu.gtl`      (Top copper pads, thermal pads & 24V/5V/3V3/signal traces)
      * `rwc_filament0-B_Cu.gbl`      (Bottom copper GND return, 24V VMOT bus & signal crossings)
      * `rwc_filament0-F_Mask.gts`    (Top soldermask openings, +0.05 mm expansion)
      * `rwc_filament0-B_Mask.gbs`    (Bottom soldermask openings, +0.05 mm expansion)
      * `rwc_filament0-F_SilkS.gto`   (Top silkscreen outlines, Pin-1 dots & legends)
      * `rwc_filament0-B_SilkS.gbo`   (Bottom silkscreen safety legend & board revision)
      * `rwc_filament0-Edge_Cuts.gm1` (Closed 62.0 x 42.0 mm chamfered board outline)
  - Standard Excellon 2 drill file (`rwc_filament0.drl`) with 4x M3 NPTH mounting holes,
    THT screw-terminal / JST-XH / stepper header pins, and 0.30 mm stitched vias
  - Deterministic `gerbers_jlc.zip` ready for direct upload to JLCPCB / PCBWay / OSHPark
  - CSV-injection-safe JLCPCB `bom_jlc.csv` & `cpl_jlc.csv` (100% Top-only Economic PCBA)
  - Editable KiCad 8 `.kicad_pcb` S-expression board file (`rwc_filament0.kicad_pcb`)
  - 2D orthogonal precision engineering previews (`filament0_pcb_top.svg`, `filament0_pcb_bottom.svg`)
  - RWAP v1 manifest (`filament0_pcb_manifest.json`, `schema: "rwap.catalog.v1"`,
    `truth_layer: "gerber_2d_cam"`, `verification_state: "DESIGN_CAD"`)
  - Built-in DFM geometry verifier (closed 62x42 mm outline, edge clearance >= 0.30 mm,
    min trace >= 0.15 mm, min drill >= 0.30 mm, 0 same-layer courtyard collisions,
    0 same-layer different-net trace crossings, 100% BOM<->CPL parity, <= 48V DC safety gate)

Honesty / Safety Note:
  This procedural v0.1 pack is tagged `BENCH_PROTOTYPE_ERC_REVIEW_REQUIRED`: electrical schematic
  ERC and pin-level netlist sign-off by an engineer is required before submitting paid production.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
import os
import pathlib
import re
import secrets
import sys
import zipfile
from dataclasses import dataclass
from typing import Any
from xml.sax.saxutils import escape as xml_escape

sys.dont_write_bytecode = True

HERE = pathlib.Path(__file__).resolve().parent

BOARD_W_MM = 62.0
BOARD_H_MM = 42.0
BOARD_THICKNESS_MM = 1.6
CORNER_CHAMFER_MM = 1.0
MASK_EXPANSION_MM = 0.05
MIN_TRACE_SPEC_MM = 0.15
MIN_DRILL_SPEC_MM = 0.30
MIN_EDGE_CLEARANCE_MM = 0.30
MAX_ALLOWED_VOLTAGE_V = 48.0
NOMINAL_VOLTAGE_V = 24.0

# Fixed deterministic timestamps for bit-reproducible ZIP & RWAP v1 manifest SHA-256 digests.
DETERMINISTIC_ZIP_DT = (2026, 12, 30, 0, 0, 0)
DETERMINISTIC_GENERATED_AT = "2026-12-30T00:00:00Z"
UTC_TS_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$")
LCSC_PART_RE = re.compile(r"^C[0-9]{4,9}$")

# Minimal 3x5 vector stroke font for silkscreen legends (normalized to 0..1 width, 0..1 height).
STROKE_FONT: dict[str, list[tuple[tuple[float, float], tuple[float, float]]]] = {
    "0": [((0, 0), (1, 0)), ((1, 0), (1, 1)), ((1, 1), (0, 1)), ((0, 1), (0, 0)), ((0, 0), (1, 1))],
    "1": [((0.5, 0), (0.5, 1)), ((0.2, 0.8), (0.5, 1)), ((0.15, 0), (0.85, 0))],
    "2": [((0.05, 0.95), (0.95, 0.95)), ((0.95, 0.95), (0.95, 0.5)), ((0.95, 0.5), (0.05, 0.5)), ((0.05, 0.5), (0.05, 0)), ((0.05, 0), (0.95, 0))],
    "3": [((0, 1), (1, 1)), ((1, 1), (1, 0)), ((0, 0.5), (1, 0.5)), ((0, 0), (1, 0))],
    "4": [((0, 1), (0, 0.5)), ((0, 0.5), (1, 0.5)), ((1, 1), (1, 0))],
    "5": [((1, 1), (0, 1)), ((0, 1), (0, 0.5)), ((0, 0.5), (1, 0.5)), ((1, 0.5), (1, 0)), ((1, 0), (0, 0))],
    "6": [((1, 1), (0, 1)), ((0, 1), (0, 0)), ((0, 0), (1, 0)), ((1, 0), (1, 0.5)), ((1, 0.5), (0, 0.5))],
    "7": [((0, 1), (1, 1)), ((1, 1), (0.4, 0))],
    "8": [((0, 0), (1, 0)), ((1, 0), (1, 1)), ((1, 1), (0, 1)), ((0, 1), (0, 0)), ((0, 0.5), (1, 0.5))],
    "9": [((1, 0), (1, 1)), ((1, 1), (0, 1)), ((0, 1), (0, 0.5)), ((0, 0.5), (1, 0.5)), ((0, 0), (1, 0))],
    "A": [((0, 0), (0.5, 1)), ((0.5, 1), (1, 0)), ((0.2, 0.4), (0.8, 0.4))],
    "B": [((0, 0), (0, 1)), ((0, 1), (0.8, 1)), ((0.8, 1), (1, 0.75)), ((1, 0.75), (0.8, 0.5)), ((0, 0.5), (0.8, 0.5)), ((0.8, 0.5), (1, 0.25)), ((1, 0.25), (0.8, 0)), ((0.8, 0), (0, 0))],
    "C": [((1, 1), (0, 1)), ((0, 1), (0, 0)), ((0, 0), (1, 0))],
    "D": [((0, 0), (0, 1)), ((0, 1), (0.7, 1)), ((0.7, 1), (1, 0.7)), ((1, 0.7), (1, 0.3)), ((1, 0.3), (0.7, 0)), ((0.7, 0), (0, 0))],
    "E": [((1, 1), (0, 1)), ((0, 1), (0, 0)), ((0, 0), (1, 0)), ((0, 0.5), (0.8, 0.5))],
    "F": [((1, 1), (0, 1)), ((0, 1), (0, 0)), ((0, 0.5), (0.8, 0.5))],
    "G": [((1, 1), (0, 1)), ((0, 1), (0, 0)), ((0, 0), (1, 0)), ((1, 0), (1, 0.5)), ((1, 0.5), (0.5, 0.5))],
    "H": [((0, 0), (0, 1)), ((1, 0), (1, 1)), ((0, 0.5), (1, 0.5))],
    "I": [((0.2, 1), (0.8, 1)), ((0.5, 1), (0.5, 0)), ((0.2, 0), (0.8, 0))],
    "J": [((0.2, 1), (1, 1)), ((0.7, 1), (0.7, 0.2)), ((0.7, 0.2), (0.4, 0)), ((0.4, 0), (0, 0.2))],
    "K": [((0, 0), (0, 1)), ((1, 1), (0, 0.5)), ((0, 0.5), (1, 0))],
    "L": [((0, 1), (0, 0)), ((0, 0), (1, 0))],
    "M": [((0, 0), (0, 1)), ((0, 1), (0.5, 0.4)), ((0.5, 0.4), (1, 1)), ((1, 1), (1, 0))],
    "N": [((0, 0), (0, 1)), ((0, 1), (1, 0)), ((1, 0), (1, 1))],
    "O": [((0, 0), (1, 0)), ((1, 0), (1, 1)), ((1, 1), (0, 1)), ((0, 1), (0, 0))],
    "P": [((0, 0), (0, 1)), ((0, 1), (1, 1)), ((1, 1), (1, 0.5)), ((1, 0.5), (0, 0.5))],
    "Q": [((0, 0), (1, 0)), ((1, 0), (1, 1)), ((1, 1), (0, 1)), ((0, 1), (0, 0)), ((0.5, 0.4), (1, 0))],
    "R": [((0, 0), (0, 1)), ((0, 1), (1, 1)), ((1, 1), (1, 0.5)), ((1, 0.5), (0, 0.5)), ((0.4, 0.5), (1, 0))],
    "S": [((1, 1), (0, 1)), ((0, 1), (0, 0.5)), ((0, 0.5), (1, 0.5)), ((1, 0.5), (1, 0)), ((1, 0), (0, 0))],
    "T": [((0, 1), (1, 1)), ((0.5, 1), (0.5, 0))],
    "U": [((0, 1), (0, 0)), ((0, 0), (1, 0)), ((1, 0), (1, 1))],
    "V": [((0, 1), (0.5, 0)), ((0.5, 0), (1, 1))],
    "W": [((0, 1), (0.22, 0)), ((0.22, 0), (0.5, 0.55)), ((0.5, 0.55), (0.78, 0)), ((0.78, 0), (1, 1))],
    "X": [((0, 1), (1, 0)), ((0, 0), (1, 1))],
    "Y": [((0, 1), (0.5, 0.5)), ((1, 1), (0.5, 0.5)), ((0.5, 0.5), (0.5, 0))],
    "Z": [((0, 1), (1, 1)), ((1, 1), (0, 0)), ((0, 0), (1, 0))],
    "-": [((0.1, 0.5), (0.9, 0.5))],
    ".": [((0.4, 0), (0.6, 0)), ((0.5, 0), (0.5, 0.15))],
    "+": [((0.5, 0.2), (0.5, 0.8)), ((0.1, 0.5), (0.9, 0.5))],
    "/": [((0.1, 0), (0.9, 1))],
    " ": [],
}


@dataclass(frozen=True)
class Pad:
    x: float
    y: float
    w: float
    h: float
    shape: str = "rect"  # "rect" | "circle"
    layer: str = "Top"   # "Top" | "Bottom" | "Both"
    drill: float = 0.0
    net: str = ""
    edge_launch: bool = False


@dataclass(frozen=True)
class Trace:
    x1: float
    y1: float
    x2: float
    y2: float
    width: float
    layer: str = "Top"  # "Top" | "Bottom"
    net: str = ""


@dataclass(frozen=True)
class Via:
    x: float
    y: float
    outer_d: float = 0.60
    drill_d: float = 0.30
    net: str = ""


@dataclass(frozen=True)
class Hole:
    x: float
    y: float
    drill_d: float
    plated: bool = False
    label: str = ""


@dataclass(frozen=True)
class FootprintSpec:
    courtyard_w: float
    courtyard_h: float
    pads: list[tuple[float, float, float, float, str, float]]  # dx, dy, w, h, shape, drill
    edge_launch: bool = False
    antenna_keepout: tuple[float, float, float, float] | None = None


def _build_footprint_library() -> dict[str, FootprintSpec]:
    """IPC-7351 / manufacturer-nominal footprints for Filament-0 24V Controller components."""
    lib: dict[str, FootprintSpec] = {}

    # 1) ESP32-S3-WROOM-1 (18.0 x 25.5 mm module, local +X is PCB antenna keepout)
    esp_pads: list[tuple[float, float, float, float, str, float]] = []
    for i in range(12):
        dy = (i - 5.5) * 1.27
        esp_pads.append((-8.2, dy, 1.5, 0.85, "rect", 0.0))
    for i in range(10):
        dx = -7.0 + i * 1.15
        esp_pads.append((dx, 11.8, 0.75, 1.5, "rect", 0.0))
        esp_pads.append((dx, -11.8, 0.75, 1.5, "rect", 0.0))
    for ix in (-1, 0, 1):
        for iy in (-1, 0, 1):
            esp_pads.append((-2.2 + ix * 1.8, iy * 1.8, 1.2, 1.2, "rect", 0.0))
    lib["ESP32-S3-WROOM-1"] = FootprintSpec(
        courtyard_w=17.6,
        courtyard_h=25.0,
        pads=esp_pads,
        antenna_keepout=(3.5, -9.0, 8.8, 9.0),
    )

    # 2) SOIC-8-EP (TPS5430DDAR 36V 3A 24V->5V Buck)
    soic8_pads: list[tuple[float, float, float, float, str, float]] = []
    for i in range(4):
        dy = (1.5 - i) * 1.27
        soic8_pads.append((-2.45, dy, 1.55, 0.65, "rect", 0.0))
        soic8_pads.append((2.45, dy, 1.55, 0.65, "rect", 0.0))
    lib["SOIC-8-EP"] = FootprintSpec(
        courtyard_w=6.6,
        courtyard_h=5.2,
        pads=soic8_pads + [(0.0, 0.0, 2.4, 3.2, "rect", 0.0)],
    )

    # 3) SOT-223 (AMS1117-3.3 5V->3.3V LDO)
    lib["SOT-223"] = FootprintSpec(
        courtyard_w=7.0,
        courtyard_h=6.8,
        pads=[
            (-2.3, -2.9, 1.1, 1.6, "rect", 0.0),
            (0.0, -2.9, 1.1, 1.6, "rect", 0.0),
            (2.3, -2.9, 1.1, 1.6, "rect", 0.0),
            (0.0, 2.9, 3.4, 1.8, "rect", 0.0),
        ],
    )

    # 4) TO-252 / DPAK (AOD4184A 40V 50A N-Ch MOSFET for 24V Heater & 24V Fan)
    lib["TO-252"] = FootprintSpec(
        courtyard_w=7.2,
        courtyard_h=10.4,
        pads=[
            (0.0, 2.2, 5.8, 5.6, "rect", 0.0),     # Drain thermal tab
            (-2.28, -3.7, 1.4, 2.6, "rect", 0.0),  # Gate
            (2.28, -3.7, 1.4, 2.6, "rect", 0.0),   # Source
        ],
    )

    # 5) USB-C 16-pin receptacle (edge-mounted along -X edge)
    usbc_pads: list[tuple[float, float, float, float, str, float]] = [
        (-1.8, 4.3, 1.6, 1.6, "circle", 0.85),
        (-1.8, -4.3, 1.6, 1.6, "circle", 0.85),
        (1.8, 4.3, 1.6, 1.6, "circle", 0.85),
        (1.8, -4.3, 1.6, 1.6, "circle", 0.85),
    ]
    for i in range(12):
        dy = (i - 5.5) * 0.55
        usbc_pads.append((2.4, dy, 1.3, 0.32, "rect", 0.0))
    lib["USB-C-16P"] = FootprintSpec(courtyard_w=7.2, courtyard_h=9.6, pads=usbc_pads, edge_launch=True)

    # 6) 2-pin 5.08 mm 10A screw terminal (24V DC input & 24V 50W heater output)
    lib["TB_2P_5.08"] = FootprintSpec(
        courtyard_w=10.2,
        courtyard_h=7.6,
        pads=[
            (-2.54, 0.0, 3.0, 3.0, "circle", 1.30),
            (2.54, 0.0, 3.0, 3.0, "circle", 1.30),
        ],
    )

    # 7) JST-XH-2P (2.5 mm pitch: Cooling Fan, Thermal-Cutoff Fuse, NTC TH1 & TH2)
    lib["JST-XH-2P"] = FootprintSpec(
        courtyard_w=7.4,
        courtyard_h=5.4,
        pads=[
            (-1.25, 0.0, 1.7, 1.7, "circle", 0.90),
            (1.25, 0.0, 1.7, 1.7, "circle", 0.90),
        ],
    )

    # 8) SH1.0-4P (Qwiic I2C header for inline 1.75 mm optical/Hall diameter sensor)
    lib["SH1.0-4P"] = FootprintSpec(
        courtyard_w=6.2,
        courtyard_h=4.4,
        pads=[
            (-1.5, 1.4, 0.6, 1.5, "rect", 0.0),
            (-0.5, 1.4, 0.6, 1.5, "rect", 0.0),
            (0.5, 1.4, 0.6, 1.5, "rect", 0.0),
            (1.5, 1.4, 0.6, 1.5, "rect", 0.0),
            (-2.5, -0.8, 1.0, 1.6, "rect", 0.0),
            (2.5, -0.8, 1.0, 1.6, "rect", 0.0),
        ],
    )

    # 9) 1x6 2.54 mm Stepper Driver Header (TMC2209/A4988: VMOT_24V, GND, 3V3, EN_N, STEP, DIR)
    hdr6_pads = [((i - 2.5) * 2.54, 0.0, 1.7, 1.7, "circle", 1.00) for i in range(6)]
    lib["HDR_1x6_2.54"] = FootprintSpec(
        courtyard_w=16.0,
        courtyard_h=3.4,
        pads=hdr6_pads,
    )

    # 10) SMD Tactile E-STOP Switch (5.1 x 5.1 mm body)
    lib["SW_TACT_5x5"] = FootprintSpec(
        courtyard_w=5.8,
        courtyard_h=5.8,
        pads=[
            (-2.4, 1.8, 1.2, 0.9, "rect", 0.0),
            (2.4, 1.8, 1.2, 0.9, "rect", 0.0),
            (-2.4, -1.8, 1.2, 0.9, "rect", 0.0),
            (2.4, -1.8, 1.2, 0.9, "rect", 0.0),
        ],
    )

    # 11) SMD Passives & Power Discretes
    lib["R_0603"] = FootprintSpec(
        courtyard_w=2.4,
        courtyard_h=1.2,
        pads=[(-0.8, 0.0, 0.85, 0.95, "rect", 0.0), (0.8, 0.0, 0.85, 0.95, "rect", 0.0)],
    )
    lib["C_0603"] = lib["R_0603"]
    lib["LED_0603"] = lib["R_0603"]
    lib["C_0805"] = FootprintSpec(
        courtyard_w=3.0,
        courtyard_h=1.7,
        pads=[(-0.95, 0.0, 1.0, 1.35, "rect", 0.0), (0.95, 0.0, 1.0, 1.35, "rect", 0.0)],
    )
    lib["C_1206"] = FootprintSpec(
        courtyard_w=4.4,
        courtyard_h=2.2,
        pads=[(-1.5, 0.0, 1.2, 1.8, "rect", 0.0), (1.5, 0.0, 1.2, 1.8, "rect", 0.0)],
    )
    lib["DO-214AC"] = FootprintSpec(
        courtyard_w=5.2,
        courtyard_h=2.8,
        pads=[(-2.0, 0.0, 1.5, 2.0, "rect", 0.0), (2.0, 0.0, 1.5, 2.0, "rect", 0.0)],
    )
    lib["IND_5x5"] = FootprintSpec(
        courtyard_w=5.6,
        courtyard_h=5.6,
        pads=[(-2.0, 0.0, 1.6, 4.4, "rect", 0.0), (2.0, 0.0, 1.6, 4.4, "rect", 0.0)],
    )
    return lib


FOOTPRINTS = _build_footprint_library()


def _default_bom_and_cpl() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Canonical 100% Top-only JLCPCB Economic PCBA BOM & CPL for RWC Filament-0 24V Controller."""
    bom: list[dict[str, Any]] = [
        # Core MCU & Power Conversion (24V -> 5V -> 3.3V)
        {"designator": "U1", "comment": "ESP32-S3-WROOM-1-N16R8", "footprint": "ESP32-S3-WROOM-1", "lcsc_part": "C2913202"},
        {"designator": "U2", "comment": "TPS5430DDAR 36V 3A 24V-5V Buck", "footprint": "SOIC-8-EP", "lcsc_part": "C9864"},
        {"designator": "U3", "comment": "AMS1117-3.3 5V-3.3V LDO", "footprint": "SOT-223", "lcsc_part": "C6186"},
        # 24V Heater & 24V Cooling-Fan Low-Side N-Channel Power MOSFETs
        {"designator": "Q1", "comment": "AOD4184A 40V 50A Heater MOSFET", "footprint": "TO-252", "lcsc_part": "C20896"},
        {"designator": "Q2", "comment": "AOD4184A 40V 50A Cooling Fan MOSFET", "footprint": "TO-252", "lcsc_part": "C20896"},
        # Connectors, Terminals & Headers (USB-C, 24V In, Heater Out, Fan, TCO Fuse, Stepper, Dual NTC, Diameter)
        {"designator": "J1", "comment": "TYPE-C-31-M-12 USB Serial/Flash", "footprint": "USB-C-16P", "lcsc_part": "C165948"},
        {"designator": "J2", "comment": "KF301-2P 5.08mm 24V DC Input", "footprint": "TB_2P_5.08", "lcsc_part": "C8465"},
        {"designator": "J3", "comment": "KF301-2P 5.08mm 24V 50W Heater Out", "footprint": "TB_2P_5.08", "lcsc_part": "C8465"},
        {"designator": "J4", "comment": "JST-XH-2P 24V Cooling Fan", "footprint": "JST-XH-2P", "lcsc_part": "C158011"},
        {"designator": "J5", "comment": "JST-XH-2P Thermal-Cutoff Fuse/NC E-Stop", "footprint": "JST-XH-2P", "lcsc_part": "C158011"},
        {"designator": "J6", "comment": "1x6 2.54mm TMC2209/A4988 Stepper Header", "footprint": "HDR_1x6_2.54", "lcsc_part": "C124376"},
        {"designator": "J7", "comment": "JST-XH-2P Primary NTC 100K Thermistor", "footprint": "JST-XH-2P", "lcsc_part": "C158011"},
        {"designator": "J8", "comment": "JST-XH-2P Redundant NTC 100K Thermistor", "footprint": "JST-XH-2P", "lcsc_part": "C158011"},
        {"designator": "J9", "comment": "SH1.0-4P Qwiic 1.75mm Diameter Gauge", "footprint": "SH1.0-4P", "lcsc_part": "C160404"},
        # E-STOP Tactile Switch
        {"designator": "SW1", "comment": "TS-1187A E-STOP Tactile Switch", "footprint": "SW_TACT_5x5", "lcsc_part": "C318884"},
        # Buck Inductor, Flyback/Freewheeling Schottky Diodes & Status LEDs
        {"designator": "L1", "comment": "22uH 3A SMD 5x5 Buck Inductor", "footprint": "IND_5x5", "lcsc_part": "C167222"},
        {"designator": "D1", "comment": "SS34 40V 3A Buck Schottky", "footprint": "DO-214AC", "lcsc_part": "C8678"},
        {"designator": "D2", "comment": "SS34 40V 3A Heater Flyback Diode", "footprint": "DO-214AC", "lcsc_part": "C8678"},
        {"designator": "D3", "comment": "SS34 40V 3A Fan Flyback Diode", "footprint": "DO-214AC", "lcsc_part": "C8678"},
        {"designator": "D4", "comment": "Green 0603 Power 3V3 LED", "footprint": "LED_0603", "lcsc_part": "C72043"},
        {"designator": "D5", "comment": "Amber 0603 Heater Active LED", "footprint": "LED_0603", "lcsc_part": "C72038"},
        {"designator": "D6", "comment": "Red 0603 E-STOP Fault LED", "footprint": "LED_0603", "lcsc_part": "C2286"},
        # Gate Drive, Dual-NTC 4.7k Pull-Ups, I2C Pull-Ups, Buck Feedback & LED Limit Resistors
        {"designator": "R1", "comment": "100R 1% 0603 Q1 Heater Gate Series", "footprint": "R_0603", "lcsc_part": "C22775"},
        {"designator": "R2", "comment": "10k 1% 0603 Q1 Gate Fail-Open Pulldown", "footprint": "R_0603", "lcsc_part": "C25804"},
        {"designator": "R3", "comment": "100R 1% 0603 Q2 Fan Gate Series", "footprint": "R_0603", "lcsc_part": "C22775"},
        {"designator": "R4", "comment": "10k 1% 0603 Q2 Gate Fail-Open Pulldown", "footprint": "R_0603", "lcsc_part": "C25804"},
        {"designator": "R5", "comment": "4.7k 1% 0603 NTC TH1 Pull-Up", "footprint": "R_0603", "lcsc_part": "C23162"},
        {"designator": "R6", "comment": "4.7k 1% 0603 NTC TH2 Pull-Up", "footprint": "R_0603", "lcsc_part": "C23162"},
        {"designator": "R7", "comment": "4.7k 1% 0603 I2C SDA Pull-Up", "footprint": "R_0603", "lcsc_part": "C23162"},
        {"designator": "R8", "comment": "4.7k 1% 0603 I2C SCL Pull-Up", "footprint": "R_0603", "lcsc_part": "C23162"},
        {"designator": "R9", "comment": "10k 1% 0603 Buck 5V FB Top", "footprint": "R_0603", "lcsc_part": "C25804"},
        {"designator": "R10", "comment": "3.3k 1% 0603 Buck 5V FB Bottom", "footprint": "R_0603", "lcsc_part": "C22978"},
        {"designator": "R11", "comment": "1k 1% 0603 Power LED Current Limit", "footprint": "R_0603", "lcsc_part": "C21190"},
        {"designator": "R12", "comment": "1k 1% 0603 Heater LED Current Limit", "footprint": "R_0603", "lcsc_part": "C21190"},
        {"designator": "R13", "comment": "1k 1% 0603 E-STOP LED Current Limit", "footprint": "R_0603", "lcsc_part": "C21190"},
        {"designator": "R14", "comment": "10k 1% 0603 E-STOP Switch Pull-Up", "footprint": "R_0603", "lcsc_part": "C25804"},
        # Input/Output Bulk & Dual-Thermistor ADC Filter Capacitors
        {"designator": "C1", "comment": "10uF 50V 1206 24V Input Bulk Cap", "footprint": "C_1206", "lcsc_part": "C13585"},
        {"designator": "C2", "comment": "22uF 25V 0805 5V Buck Output Cap", "footprint": "C_0805", "lcsc_part": "C45783"},
        {"designator": "C3", "comment": "100nF 50V 0603 Buck Boot/Bypass Cap", "footprint": "C_0603", "lcsc_part": "C14663"},
        {"designator": "C4", "comment": "22uF 25V 0805 3.3V LDO Output Cap", "footprint": "C_0805", "lcsc_part": "C45783"},
        {"designator": "C5", "comment": "100nF 50V 0603 MCU 3.3V Decoupling", "footprint": "C_0603", "lcsc_part": "C14663"},
        {"designator": "C6", "comment": "100nF 50V 0603 NTC TH1 ADC Filter", "footprint": "C_0603", "lcsc_part": "C14663"},
        {"designator": "C7", "comment": "100nF 50V 0603 NTC TH2 ADC Filter", "footprint": "C_0603", "lcsc_part": "C14663"},
    ]

    cpl: list[dict[str, Any]] = [
        {"designator": "U1", "mid_x_mm": 52.0, "mid_y_mm": 21.0, "layer": "Top", "rotation_deg": 0.0},
        {"designator": "U2", "mid_x_mm": 34.0, "mid_y_mm": 29.5, "layer": "Top", "rotation_deg": 0.0},
        {"designator": "U3", "mid_x_mm": 34.5, "mid_y_mm": 13.5, "layer": "Top", "rotation_deg": 0.0},
        {"designator": "Q1", "mid_x_mm": 24.5, "mid_y_mm": 26.8, "layer": "Top", "rotation_deg": 0.0},
        {"designator": "Q2", "mid_x_mm": 12.5, "mid_y_mm": 19.8, "layer": "Top", "rotation_deg": 0.0},
        {"designator": "J1", "mid_x_mm": 4.0, "mid_y_mm": 19.0, "layer": "Top", "rotation_deg": 0.0},
        {"designator": "J2", "mid_x_mm": 12.5, "mid_y_mm": 37.5, "layer": "Top", "rotation_deg": 0.0},
        {"designator": "J3", "mid_x_mm": 24.5, "mid_y_mm": 37.5, "layer": "Top", "rotation_deg": 0.0},
        {"designator": "J4", "mid_x_mm": 12.5, "mid_y_mm": 29.5, "layer": "Top", "rotation_deg": 0.0},
        {"designator": "J5", "mid_x_mm": 34.5, "mid_y_mm": 38.2, "layer": "Top", "rotation_deg": 0.0},
        {"designator": "J6", "mid_x_mm": 45.0, "mid_y_mm": 3.6, "layer": "Top", "rotation_deg": 0.0},
        {"designator": "J7", "mid_x_mm": 11.5, "mid_y_mm": 4.0, "layer": "Top", "rotation_deg": 0.0},
        {"designator": "J8", "mid_x_mm": 20.5, "mid_y_mm": 4.0, "layer": "Top", "rotation_deg": 0.0},
        {"designator": "J9", "mid_x_mm": 29.0, "mid_y_mm": 3.8, "layer": "Top", "rotation_deg": 0.0},
        {"designator": "SW1", "mid_x_mm": 4.3, "mid_y_mm": 10.2, "layer": "Top", "rotation_deg": 0.0},
        {"designator": "L1", "mid_x_mm": 34.0, "mid_y_mm": 22.8, "layer": "Top", "rotation_deg": 0.0},
        {"designator": "D1", "mid_x_mm": 39.5, "mid_y_mm": 29.5, "layer": "Top", "rotation_deg": 90.0},
        {"designator": "D2", "mid_x_mm": 24.5, "mid_y_mm": 19.2, "layer": "Top", "rotation_deg": 0.0},
        {"designator": "D3", "mid_x_mm": 18.8, "mid_y_mm": 29.5, "layer": "Top", "rotation_deg": 90.0},
        {"designator": "D4", "mid_x_mm": 3.2, "mid_y_mm": 33.0, "layer": "Top", "rotation_deg": 0.0},
        {"designator": "D5", "mid_x_mm": 3.2, "mid_y_mm": 30.2, "layer": "Top", "rotation_deg": 0.0},
        {"designator": "D6", "mid_x_mm": 3.2, "mid_y_mm": 27.4, "layer": "Top", "rotation_deg": 0.0},
        {"designator": "R1", "mid_x_mm": 24.5, "mid_y_mm": 15.8, "layer": "Top", "rotation_deg": 0.0},
        {"designator": "R2", "mid_x_mm": 24.5, "mid_y_mm": 13.6, "layer": "Top", "rotation_deg": 0.0},
        {"designator": "R3", "mid_x_mm": 18.5, "mid_y_mm": 22.8, "layer": "Top", "rotation_deg": 0.0},
        {"designator": "R4", "mid_x_mm": 18.5, "mid_y_mm": 20.4, "layer": "Top", "rotation_deg": 0.0},
        {"designator": "R5", "mid_x_mm": 11.5, "mid_y_mm": 9.2, "layer": "Top", "rotation_deg": 0.0},
        {"designator": "R6", "mid_x_mm": 20.5, "mid_y_mm": 9.2, "layer": "Top", "rotation_deg": 0.0},
        {"designator": "R7", "mid_x_mm": 28.5, "mid_y_mm": 9.0, "layer": "Top", "rotation_deg": 0.0},
        {"designator": "R8", "mid_x_mm": 28.5, "mid_y_mm": 11.2, "layer": "Top", "rotation_deg": 0.0},
        {"designator": "R9", "mid_x_mm": 39.8, "mid_y_mm": 19.8, "layer": "Top", "rotation_deg": 0.0},
        {"designator": "R10", "mid_x_mm": 39.8, "mid_y_mm": 17.8, "layer": "Top", "rotation_deg": 0.0},
        {"designator": "R11", "mid_x_mm": 6.4, "mid_y_mm": 33.0, "layer": "Top", "rotation_deg": 0.0},
        {"designator": "R12", "mid_x_mm": 6.4, "mid_y_mm": 30.2, "layer": "Top", "rotation_deg": 0.0},
        {"designator": "R13", "mid_x_mm": 6.4, "mid_y_mm": 27.4, "layer": "Top", "rotation_deg": 0.0},
        {"designator": "R14", "mid_x_mm": 15.8, "mid_y_mm": 9.2, "layer": "Top", "rotation_deg": 0.0},
        {"designator": "C1", "mid_x_mm": 34.0, "mid_y_mm": 33.8, "layer": "Top", "rotation_deg": 0.0},
        {"designator": "C2", "mid_x_mm": 39.8, "mid_y_mm": 24.5, "layer": "Top", "rotation_deg": 0.0},
        {"designator": "C3", "mid_x_mm": 39.8, "mid_y_mm": 22.0, "layer": "Top", "rotation_deg": 0.0},
        {"designator": "C4", "mid_x_mm": 40.2, "mid_y_mm": 14.5, "layer": "Top", "rotation_deg": 0.0},
        {"designator": "C5", "mid_x_mm": 40.2, "mid_y_mm": 11.8, "layer": "Top", "rotation_deg": 0.0},
        {"designator": "C6", "mid_x_mm": 11.5, "mid_y_mm": 11.4, "layer": "Top", "rotation_deg": 0.0},
        {"designator": "C7", "mid_x_mm": 20.5, "mid_y_mm": 11.4, "layer": "Top", "rotation_deg": 0.0},
    ]
    return bom, cpl


def _rotate_pt(dx: float, dy: float, deg: float) -> tuple[float, float]:
    rad = math.radians(deg)
    c = math.cos(rad)
    s = math.sin(rad)
    return (dx * c - dy * s, dx * s + dy * c)


def _rotate_rect_wh(w: float, h: float, deg: float) -> tuple[float, float]:
    norm = int(round(deg)) % 180
    if norm == 90:
        return (h, w)
    return (w, h)


def _gerber_coord(mm: float) -> int:
    # FSLAX46Y46 -> 6 decimal places in millimeters (1 unit = 1e-6 mm = 1 nm)
    return int(round(mm * 1_000_000))


class GerberWriter:
    """Strict RS-274X + Gerber X2 layer writer (`%FSLAX46Y46*%`, `%MOMM*%`)."""

    def __init__(
        self,
        *,
        file_function: str,
        polarity: str = "Positive",
        part_title: str = "RWC Filament-0 24V Controller v0.1",
    ) -> None:
        self.file_function = file_function
        self.polarity = polarity
        self.part_title = part_title
        self._apertures: dict[tuple[Any, ...], int] = {}
        self._aperture_defs: list[str] = []
        self._commands: list[str] = []
        self._active_d: int | None = None

    def _get_aperture(self, shape: str, *dims: float) -> int:
        key = (shape, *[round(d, 4) for d in dims])
        code = self._apertures.get(key)
        if code is None:
            code = 10 + len(self._apertures)
            self._apertures[key] = code
            if shape == "C":
                self._aperture_defs.append(f"%ADD{code}C,{dims[0]:.4f}*%")
            elif shape == "R":
                self._aperture_defs.append(f"%ADD{code}R,{dims[0]:.4f}X{dims[1]:.4f}*%")
            else:
                raise ValueError(f"Unsupported aperture shape: {shape}")
        return code

    def _select(self, dcode: int) -> None:
        if self._active_d != dcode:
            self._commands.append(f"D{dcode}*")
            self._active_d = dcode

    def flash_circle(self, x: float, y: float, diameter: float) -> None:
        dcode = self._get_aperture("C", diameter)
        self._select(dcode)
        self._commands.append(f"X{_gerber_coord(x)}Y{_gerber_coord(y)}D03*")

    def flash_rect(self, x: float, y: float, w: float, h: float) -> None:
        dcode = self._get_aperture("R", w, h)
        self._select(dcode)
        self._commands.append(f"X{_gerber_coord(x)}Y{_gerber_coord(y)}D03*")

    def draw_line(self, x1: float, y1: float, x2: float, y2: float, width: float) -> None:
        dcode = self._get_aperture("C", width)
        self._select(dcode)
        self._commands.append(f"X{_gerber_coord(x1)}Y{_gerber_coord(y1)}D02*")
        self._commands.append(f"X{_gerber_coord(x2)}Y{_gerber_coord(y2)}D01*")

    def draw_polyline(self, pts: list[tuple[float, float]], width: float, *, closed: bool = False) -> None:
        if len(pts) < 2:
            return
        dcode = self._get_aperture("C", width)
        self._select(dcode)
        x0, y0 = pts[0]
        self._commands.append(f"X{_gerber_coord(x0)}Y{_gerber_coord(y0)}D02*")
        for x, y in pts[1:]:
            self._commands.append(f"X{_gerber_coord(x)}Y{_gerber_coord(y)}D01*")
        if closed:
            self._commands.append(f"X{_gerber_coord(x0)}Y{_gerber_coord(y0)}D01*")

    def draw_text(self, text: str, x: float, y: float, *, height: float = 1.0, stroke: float = 0.16) -> None:
        cursor = x
        char_w = height * 0.68
        advance = height * 1.06
        for ch in text.upper():
            segs = STROKE_FONT.get(ch, [])
            for (ax, ay), (bx, by) in segs:
                self.draw_line(
                    cursor + ax * char_w,
                    y + ay * height,
                    cursor + bx * char_w,
                    y + by * height,
                    stroke,
                )
            cursor += advance

    def render(self) -> str:
        lines = [
            f"G04 {self.part_title} -- {self.file_function}*",
            "%TF.GenerationSoftware,RealWorldClaw,compile_filament0_pcb,0.1.0*%",
            f"%TF.FileFunction,{self.file_function}*%",
            f"%TF.FilePolarity,{self.polarity}*%",
            "%FSLAX46Y46*%",
            "%MOMM*%",
            "%LPD*%",
            *self._aperture_defs,
            "G01*",
            *self._commands,
            "M02*",
        ]
        return "\n".join(lines) + "\n"


def render_excellon_drill(holes: list[Hole]) -> str:
    """Emit standard metric Excellon 2 drill file (`METRIC,TZ`, 3.3 mm format)."""
    by_dia: dict[float, list[Hole]] = {}
    for h in holes:
        d = round(h.drill_d, 3)
        by_dia.setdefault(d, []).append(h)

    lines = [
        "M48",
        "; RealWorldClaw Filament-0 24V Controller v0.1 Excellon Drill (PTH + NPTH)",
        "; FILE_FORMAT=3:3",
        "FMAT,2",
        "METRIC,TZ",
    ]
    tool_map: list[tuple[int, float, list[Hole]]] = []
    for idx, dia in enumerate(sorted(by_dia.keys()), start=1):
        lines.append(f"T{idx}C{dia:.3f}")
        tool_map.append((idx, dia, by_dia[dia]))
    lines.append("%")
    lines.append("G90")
    lines.append("G05")
    for idx, _dia, grp in tool_map:
        lines.append(f"T{idx}")
        for h in grp:
            lines.append(f"X{h.x:.3f}Y{h.y:.3f}")
    lines.append("T0")
    lines.append("M30")
    return "\n".join(lines) + "\n"


def _board_outline_points(w: float, h: float, c: float) -> list[tuple[float, float]]:
    return [
        (c, 0.0),
        (w - c, 0.0),
        (w, c),
        (w, h - c),
        (w - c, h),
        (c, h),
        (0.0, h - c),
        (0.0, c),
    ]


def _csv_safe(val: Any) -> str:
    s = str(val if val is not None else "").replace("\r", " ").replace("\n", " ").strip()
    if s and s[0] in ("=", "+", "-", "@", "\t"):
        return "'" + s
    return s


def _render_kicad_pcb(
    *,
    w: float,
    h: float,
    outline: list[tuple[float, float]],
    placements: list[dict[str, Any]],
    traces: list[Trace],
    vias: list[Via],
    holes: list[Hole],
) -> str:
    """Emit a clean editable KiCad 8 `.kicad_pcb` S-expression board file."""
    nets = [
        "",
        "GND",
        "+24V_RAW",
        "+24V",
        "+5V",
        "+3V3",
        "HEATER_SW",
        "FAN_SW",
        "HEATER_PWM",
        "FAN_PWM",
        "TH1_ADC",
        "TH2_ADC",
        "I2C_SDA",
        "I2C_SCL",
        "STEPPER_EN",
        "STEPPER_STEP",
        "STEPPER_DIR",
        "ESTOP_NC",
    ]
    net_ids = {name: idx for idx, name in enumerate(nets)}
    lines = [
        '(kicad_pcb (version 20240108) (generator "rwc_compile_filament0_pcb")',
        f"  (general (thickness {BOARD_THICKNESS_MM}))",
        '  (paper "A4")',
        "  (layers",
        '    (0 "F.Cu" signal)',
        '    (31 "B.Cu" signal)',
        '    (36 "B.SilkS" user "B.Silkscreen")',
        '    (37 "F.SilkS" user "F.Silkscreen")',
        '    (38 "B.Mask" user)',
        '    (39 "F.Mask" user)',
        '    (44 "Edge.Cuts" user)',
        "  )",
        *[f'  (net {idx} "{name}")' for idx, name in enumerate(nets)],
    ]

    for i in range(len(outline)):
        x1, y1 = outline[i]
        x2, y2 = outline[(i + 1) % len(outline)]
        lines.append(
            f'  (gr_line (start {x1:.3f} {h - y1:.3f}) (end {x2:.3f} {h - y2:.3f}) '
            '(stroke (width 0.15) (type solid)) (layer "Edge.Cuts"))'
        )

    for p in placements:
        layer = "F.Cu" if p["layer"] == "Top" else "B.Cu"
        fp_name = str(p["footprint"])
        des = str(p["designator"])
        val = str(p.get("comment") or des).replace('"', "'")
        x = float(p["mid_x_mm"])
        y = h - float(p["mid_y_mm"])
        rot = float(p.get("rotation_deg", 0.0))
        silk_layer = "F.SilkS" if layer == "F.Cu" else "B.SilkS"
        fab_layer = "F.Fab" if layer == "F.Cu" else "B.Fab"
        mask_layer = "F.Mask" if layer == "F.Cu" else "B.Mask"
        lines.append(f'  (footprint "RWC:{fp_name}" (layer "{layer}") (at {x:.3f} {y:.3f} {rot:.1f})')
        lines.append(f'    (property "Reference" "{des}" (at 0 -1.5 0) (layer "{silk_layer}"))')
        lines.append(f'    (property "Value" "{val}" (at 0 1.5 0) (layer "{fab_layer}"))')
        spec = FOOTPRINTS.get(fp_name)
        if spec:
            for idx, (dx, dy, pw, ph, shape, drill) in enumerate(spec.pads, start=1):
                ptype = "thru_hole" if drill > 0 else "smd"
                pshape = "circle" if shape == "circle" else "rect"
                layers_str = '"*.Cu" "*.Mask"' if drill > 0 else f'"{layer}" "{mask_layer}"'
                drill_str = f" (drill {drill:.3f})" if drill > 0 else ""
                lines.append(
                    f'    (pad "{idx}" {ptype} {pshape} (at {dx:.3f} {-dy:.3f}) '
                    f"(size {pw:.3f} {ph:.3f}){drill_str} (layers {layers_str}))"
                )
        lines.append("  )")

    for tr in traces:
        layer = "F.Cu" if tr.layer == "Top" else "B.Cu"
        nid = net_ids.get(tr.net, 0)
        lines.append(
            f'  (segment (start {tr.x1:.3f} {h - tr.y1:.3f}) (end {tr.x2:.3f} {h - tr.y2:.3f}) '
            f'(width {tr.width:.3f}) (layer "{layer}") (net {nid}))'
        )

    for v in vias:
        nid = net_ids.get(v.net, 0)
        lines.append(
            f'  (via (at {v.x:.3f} {h - v.y:.3f}) (size {v.outer_d:.3f}) '
            f'(drill {v.drill_d:.3f}) (layers "F.Cu" "B.Cu") (net {nid}))'
        )

    for idx, hole in enumerate(holes, start=1):
        if not hole.plated:
            lines.append(
                f'  (footprint "MountingHole:M3" (layer "F.Cu") (at {hole.x:.3f} {h - hole.y:.3f})'
                f' (pad "{idx}" np_thru_hole circle (at 0 0) (size {hole.drill_d:.3f} {hole.drill_d:.3f}) '
                f'(drill {hole.drill_d:.3f}) (layers "*.Cu" "*.Mask")))'
            )

    lines.append(")")
    return "\n".join(lines) + "\n"


def _net_color(net: str) -> str:
    if net in ("+24V", "+24V_RAW"):
        return "#EF4444"
    if net in ("HEATER_SW", "FAN_SW"):
        return "#F97316"
    if net == "+5V":
        return "#F59E0B"
    if net == "+3V3":
        return "#38BDF8"
    if net in ("TH1_ADC", "TH2_ADC"):
        return "#E879F9"
    if net == "ESTOP_NC":
        return "#FB7185"
    if net == "GND":
        return "#22C55E"
    return "#A3E635"


def _render_svg_preview(
    *,
    side: str,
    w: float,
    h: float,
    outline: list[tuple[float, float]],
    pads: list[Pad],
    traces: list[Trace],
    vias: list[Via],
    holes: list[Hole],
    placements: list[dict[str, Any]],
) -> str:
    """Generate a high-contrast 2D orthogonal engineering SVG preview of the Top or Bottom PCB layer."""
    scale = 12.0
    pad_px = 30.0
    svg_w = w * scale + pad_px * 2
    svg_h = h * scale + pad_px * 2

    def tx(x_mm: float) -> float:
        return pad_px + (x_mm if side == "Top" else (w - x_mm)) * scale

    def ty(y_mm: float) -> float:
        return pad_px + (h - y_mm) * scale

    pts_str = " ".join(f"{tx(x):.1f},{ty(y):.1f}" for x, y in outline)
    elems = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {svg_w:.1f} {svg_h:.1f}" '
        f'width="{svg_w:.0f}" height="{svg_h:.0f}">',
        '<rect width="100%" height="100%" fill="#0E1114"/>',
        f'<polygon points="{pts_str}" fill="#143D29" stroke="#FF5416" stroke-width="2"/>',
        f'<text x="{pad_px}" y="20" fill="#F4F1EA" font-family="monospace" font-size="13" font-weight="700">'
        f'RWC FILAMENT-0 24V PCB v0.1 | {side.upper()} LAYER ({w:.0f}x{h:.0f}mm | 2L FR-4 | TOP-ONLY PCBA)</text>',
    ]
    for tr in traces:
        if tr.layer != side:
            continue
        col = _net_color(tr.net)
        elems.append(
            f'<line x1="{tx(tr.x1):.1f}" y1="{ty(tr.y1):.1f}" x2="{tx(tr.x2):.1f}" y2="{ty(tr.y2):.1f}" '
            f'stroke="{col}" stroke-width="{max(1.5, tr.width * scale):.1f}" stroke-linecap="round" opacity="0.9"/>'
        )
    for p in pads:
        if p.layer not in (side, "Both"):
            continue
        if p.shape == "circle":
            elems.append(
                f'<circle cx="{tx(p.x):.1f}" cy="{ty(p.y):.1f}" r="{p.w * scale / 2:.1f}" '
                'fill="#EAB308" stroke="#92400E" stroke-width="0.6"/>'
            )
        else:
            rw = p.w * scale
            rh = p.h * scale
            elems.append(
                f'<rect x="{tx(p.x) - rw / 2:.1f}" y="{ty(p.y) - rh / 2:.1f}" '
                f'width="{rw:.1f}" height="{rh:.1f}" fill="#EAB308" opacity="0.92"/>'
            )
    for v in vias:
        elems.append(
            f'<circle cx="{tx(v.x):.1f}" cy="{ty(v.y):.1f}" r="{v.outer_d * scale / 2:.1f}" fill="#CBD5E1"/>'
            f'<circle cx="{tx(v.x):.1f}" cy="{ty(v.y):.1f}" r="{v.drill_d * scale / 2:.1f}" fill="#0E1114"/>'
        )
    for hole in holes:
        if hole.plated:
            continue
        elems.append(
            f'<circle cx="{tx(hole.x):.1f}" cy="{ty(hole.y):.1f}" r="{hole.drill_d * scale / 2:.1f}" '
            'fill="#0E1114" stroke="#F4F1EA" stroke-width="1.2"/>'
        )
    for item in placements:
        if item["layer"] != side:
            continue
        fp = FOOTPRINTS.get(item["footprint"])
        if not fp:
            continue
        cw, ch = _rotate_rect_wh(fp.courtyard_w, fp.courtyard_h, float(item.get("rotation_deg", 0.0)))
        cx, cy = tx(float(item["mid_x_mm"])), ty(float(item["mid_y_mm"]))
        elems.append(
            f'<rect x="{cx - cw * scale / 2:.1f}" y="{cy - ch * scale / 2:.1f}" '
            f'width="{cw * scale:.1f}" height="{ch * scale:.1f}" '
            'fill="none" stroke="#F4F1EA" stroke-width="1" stroke-dasharray="3,2" opacity="0.72"/>'
        )
        elems.append(
            f'<text x="{cx:.1f}" y="{cy + 3.5:.1f}" text-anchor="middle" fill="#F4F1EA" '
            f'font-family="monospace" font-size="9" font-weight="700">{xml_escape(str(item["designator"]))}</text>'
        )
    elems.append("</svg>\n")
    return "\n".join(elems)


def _atomic_write_bytes(path: pathlib.Path, data: bytes, mode: int = 0o644) -> None:
    if path.is_symlink():
        raise ValueError(f"Refusing to write through symlink: {path.name}")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.parent / f".{path.name}.{os.getpid()}.{secrets.token_hex(4)}.tmp"
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    fd = os.open(str(tmp), flags, mode)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except Exception:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _segments_intersect(
    a1: tuple[float, float],
    a2: tuple[float, float],
    b1: tuple[float, float],
    b2: tuple[float, float],
) -> bool:
    """Return True if closed 2D segments a1-a2 and b1-b2 intersect or overlap."""
    def _orient(p: tuple[float, float], q: tuple[float, float], r: tuple[float, float]) -> float:
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])

    def _on_seg(p: tuple[float, float], q: tuple[float, float], r: tuple[float, float]) -> bool:
        eps = 1e-6
        return (
            min(p[0], r[0]) - eps <= q[0] <= max(p[0], r[0]) + eps
            and min(p[1], r[1]) - eps <= q[1] <= max(p[1], r[1]) + eps
        )

    o1 = _orient(a1, a2, b1)
    o2 = _orient(a1, a2, b2)
    o3 = _orient(b1, b2, a1)
    o4 = _orient(b1, b2, a2)
    eps = 1e-9
    if (o1 > eps and o2 < -eps or o1 < -eps and o2 > eps) and (o3 > eps and o4 < -eps or o3 < -eps and o4 > eps):
        return True
    if abs(o1) <= eps and _on_seg(a1, b1, a2):
        return True
    if abs(o2) <= eps and _on_seg(a1, b2, a2):
        return True
    if abs(o3) <= eps and _on_seg(b1, a1, b2):
        return True
    if abs(o4) <= eps and _on_seg(b1, a2, b2):
        return True
    return False


def _verify_gerber_syntax(name: str, text: str) -> None:
    if "%FSLAX46Y46*%" not in text or "%MOMM*%" not in text:
        raise ValueError(f"Gerber {name} missing RS-274X format/unit header")
    if not text.strip().endswith("M02*"):
        raise ValueError(f"Gerber {name} missing M02* EOF marker")
    if "D01*" not in text and "D03*" not in text:
        raise ValueError(f"Gerber {name} contains zero draw/flash operations")


def parse_gerber_bounds_mm(gerber_text: str) -> tuple[float, float, float, float]:
    """Parse `%FSLAX46Y46*%` metric coordinates and return `(min_x, max_x, min_y, max_y)` in mm."""
    xs: list[float] = []
    ys: list[float] = []
    for match in re.finditer(r"X(-?\d+)Y(-?\d+)D0[123]\*", gerber_text):
        xs.append(int(match.group(1)) / 1_000_000.0)
        ys.append(int(match.group(2)) / 1_000_000.0)
    if not xs or not ys:
        raise ValueError("Gerber contains no valid X/Y coordinates")
    return (min(xs), max(xs), min(ys), max(ys))


def compile_filament0_pcb(
    out_dir: pathlib.Path,
    *,
    spec_path: pathlib.Path | None = None,
    generated_at: str = DETERMINISTIC_GENERATED_AT,
) -> dict[str, Any]:
    """Compile deterministic JLCPCB-uploadable 2-layer 62x42 mm 24V Controller PCB pack for Filament-0."""
    if not UTC_TS_RE.match(generated_at):
        raise ValueError(f"generated_at must match YYYY-MM-DDTHH:MM:SSZ, got {generated_at!r}")

    resolved_spec = spec_path or (HERE / "filament0_spec.json")
    spec: dict[str, Any] = {}
    if resolved_spec.is_file():
        spec = json.loads(resolved_spec.read_text(encoding="utf-8"))

    max_voltage_v = float(spec.get("power_supply_v", NOMINAL_VOLTAGE_V))
    if max_voltage_v <= 0.0 or max_voltage_v > MAX_ALLOWED_VOLTAGE_V:
        raise ValueError(
            f"Controller PCB voltage {max_voltage_v}V violates <= {MAX_ALLOWED_VOLTAGE_V}V DC safety gate"
        )

    device_id = str(spec.get("device_id", "RWC-FILAMENT-0"))
    version = str(spec.get("version", "0.1.0"))
    w = BOARD_W_MM
    h = BOARD_H_MM

    bom, cpl = _default_bom_and_cpl()
    bom_by_des = {str(r["designator"]).strip(): r for r in bom}
    cpl_by_des = {str(r["designator"]).strip(): r for r in cpl}

    bom_only = sorted(set(bom_by_des) - set(cpl_by_des))
    cpl_only = sorted(set(cpl_by_des) - set(bom_by_des))
    if bom_only or cpl_only:
        raise ValueError(f"BOM/CPL designator mismatch: bom_only={bom_only}, cpl_only={cpl_only}")

    placements: list[dict[str, Any]] = []
    for des in sorted(cpl_by_des.keys()):
        b = bom_by_des[des]
        c = cpl_by_des[des]
        lcsc = str(b.get("lcsc_part", "")).strip().upper()
        if not LCSC_PART_RE.match(lcsc):
            raise ValueError(f"Invalid LCSC part number {lcsc!r} for {des}")
        placements.append(
            {
                "designator": des,
                "comment": str(b["comment"]),
                "footprint": str(b["footprint"]),
                "lcsc_part": lcsc,
                "mid_x_mm": float(c["mid_x_mm"]),
                "mid_y_mm": float(c["mid_y_mm"]),
                "layer": str(c.get("layer", "Top")),
                "rotation_deg": float(c.get("rotation_deg", 0.0)),
            }
        )

    # 4 corner M3 NPTH mounting holes (3.20 mm drill) for 2020 extrusion standoff mounting
    holes: list[Hole] = [
        Hole(3.5, 3.5, 3.20, plated=False, label="H1_M3"),
        Hole(w - 3.5, 3.5, 3.20, plated=False, label="H2_M3"),
        Hole(3.5, h - 3.5, 3.20, plated=False, label="H3_M3"),
        Hole(w - 3.5, h - 3.5, 3.20, plated=False, label="H4_M3"),
    ]

    pads: list[Pad] = []
    courtyards: dict[str, list[tuple[str, float, float, float, float]]] = {"Top": [], "Bottom": []}
    dfm_issues: list[str] = []

    for item in placements:
        des = item["designator"]
        fp_name = item["footprint"]
        fp = FOOTPRINTS.get(fp_name)
        if fp is None:
            raise ValueError(f"Unknown footprint {fp_name!r} for {des}")
        cx, cy = item["mid_x_mm"], item["mid_y_mm"]
        rot = item["rotation_deg"]
        layer = item["layer"]
        cw, ch = _rotate_rect_wh(fp.courtyard_w, fp.courtyard_h, rot)
        x0, x1 = cx - cw / 2.0, cx + cw / 2.0
        y0, y1 = cy - ch / 2.0, cy + ch / 2.0
        if not fp.edge_launch:
            if (
                x0 < MIN_EDGE_CLEARANCE_MM
                or x1 > w - MIN_EDGE_CLEARANCE_MM
                or y0 < MIN_EDGE_CLEARANCE_MM
                or y1 > h - MIN_EDGE_CLEARANCE_MM
            ):
                dfm_issues.append(
                    f"Component {des} courtyard ({x0:.2f}..{x1:.2f}, {y0:.2f}..{y1:.2f}) "
                    f"violates {MIN_EDGE_CLEARANCE_MM}mm board edge clearance"
                )
        courtyards[layer].append((des, x0, y0, x1, y1))

        for dx, dy, pw, ph, shape, drill in fp.pads:
            rx, ry = _rotate_pt(dx, dy, rot)
            rw, rh = _rotate_rect_wh(pw, ph, rot)
            px, py = cx + rx, cy + ry
            pad_layer = "Both" if drill > 0 else layer
            pads.append(Pad(px, py, rw, rh, shape=shape, layer=pad_layer, drill=drill, edge_launch=fp.edge_launch))
            if drill > 0:
                holes.append(Hole(px, py, drill, plated=True, label=f"{des}_PIN"))

    # 4 Top-layer bring-up multimeter test pads (+24V, +5V, +3V3, GND)
    test_pads = [
        ("TP1_24V", 41.5, 38.5, "+24V"),
        ("TP2_5V", 45.0, 38.5, "+5V"),
        ("TP3_3V3", 48.5, 38.5, "+3V3"),
        ("TP4_GND", 52.0, 38.5, "GND"),
    ]
    for tp_name, tx, ty, net in test_pads:
        pads.append(Pad(tx, ty, 1.5, 1.5, shape="circle", layer="Top", net=net))
        courtyards["Top"].append((tp_name, tx - 0.9, ty - 0.9, tx + 0.9, ty + 0.9))

    # Same-layer courtyard collision check & mounting hole keepout check
    courtyard_collisions = 0
    for layer_name, boxes in courtyards.items():
        for i in range(len(boxes)):
            d1, ax0, ay0, ax1, ay1 = boxes[i]
            for j in range(i + 1, len(boxes)):
                d2, bx0, by0, bx1, by1 = boxes[j]
                if ax0 < bx1 and ax1 > bx0 and ay0 < by1 and ay1 > by0:
                    courtyard_collisions += 1
                    dfm_issues.append(f"Same-layer courtyard collision on {layer_name}: {d1} overlaps {d2}")
            for hole in holes:
                if hole.plated:
                    continue
                r = hole.drill_d / 2.0 + 0.9  # M3 screw head / standoff clearance radius
                if ax0 < hole.x + r and ax1 > hole.x - r and ay0 < hole.y + r and ay1 > hole.y - r:
                    dfm_issues.append(f"Component {d1} ({layer_name}) encroaches on mounting hole {hole.label}")

    # Non-crossing Manhattan 24V power, MOSFET switching, dual-NTC, I2C, Stepper & E-STOP reference routing
    # (Strictly avoids ESP32-S3 +X antenna keepout zone X > 55.5 mm)
    traces: list[Trace] = [
        # +24V_RAW (1.00 mm Top): 24V DC input terminal J2 -> series thermal-cutoff fuse / NC E-STOP header J5
        Trace(9.96, 37.5, 9.96, 40.6, 1.00, "Top", "+24V_RAW"),
        Trace(9.96, 40.6, 33.25, 40.6, 1.00, "Top", "+24V_RAW"),
        Trace(33.25, 40.6, 33.25, 38.2, 1.00, "Top", "+24V_RAW"),

        # +24V fused bus (1.00 mm Top): J5 pin 2 -> J4 (Fan+), J3 (Heater+), C1/U2 Buck IN, TP1_24V, & via to VMOT
        Trace(35.75, 38.2, 35.75, 35.0, 1.00, "Top", "+24V"),
        Trace(11.25, 35.0, 54.0, 35.0, 1.00, "Top", "+24V"),
        Trace(11.25, 35.0, 11.25, 29.5, 0.80, "Top", "+24V"),
        Trace(21.96, 35.0, 21.96, 37.5, 1.00, "Top", "+24V"),
        Trace(34.0, 35.0, 34.0, 33.8, 0.80, "Top", "+24V"),
        Trace(41.5, 35.0, 41.5, 38.5, 0.60, "Top", "+24V"),

        # +24V Bottom drop (0.80 mm) to TMC2209/A4988 Stepper VMOT pin 1 (J6, X=38.65, Y=3.6)
        Trace(54.0, 35.0, 54.0, 1.0, 0.80, "Bottom", "+24V"),
        Trace(54.0, 1.0, 38.65, 1.0, 0.80, "Bottom", "+24V"),
        Trace(38.65, 1.0, 38.65, 3.6, 0.80, "Bottom", "+24V"),

        # HEATER_SW (1.00 mm): J3 pin 2 -> Bottom under +24V bus -> via to Q1 Drain -> D2 flyback
        Trace(27.04, 37.5, 27.04, 31.0, 1.00, "Bottom", "HEATER_SW"),
        Trace(27.04, 31.0, 24.5, 31.0, 1.00, "Top", "HEATER_SW"),
        Trace(24.5, 31.0, 24.5, 19.2, 1.00, "Top", "HEATER_SW"),

        # FAN_SW (0.60 mm Top): J4 pin 2 -> D3 flyback & Q2 Drain
        Trace(13.75, 29.5, 18.8, 29.5, 0.60, "Top", "FAN_SW"),
        Trace(13.75, 29.5, 13.75, 22.0, 0.60, "Top", "FAN_SW"),

        # +5V Buck output (0.60 mm Top & Bottom spur to TP2_5V): U2 -> L1 -> C2 -> U3 IN
        Trace(34.0, 27.0, 34.0, 22.8, 0.60, "Top", "+5V"),
        Trace(34.0, 22.8, 39.8, 22.8, 0.60, "Top", "+5V"),
        Trace(39.8, 22.8, 39.8, 24.5, 0.60, "Top", "+5V"),
        Trace(37.5, 22.8, 37.5, 17.0, 0.50, "Top", "+5V"),
        Trace(37.5, 17.0, 34.5, 17.0, 0.50, "Top", "+5V"),
        # +5V Bottom spur strictly in Y=25.6..38.5, X=39.8..45.0
        Trace(39.8, 25.6, 45.0, 25.6, 0.45, "Bottom", "+5V"),
        Trace(45.0, 25.6, 45.0, 38.5, 0.45, "Bottom", "+5V"),

        # +3V3 LDO output (0.40 mm Top): U3 OUT -> C4/C5 -> U1 & Bottom spur to TP3_3V3
        Trace(34.5, 10.6, 40.2, 10.6, 0.40, "Top", "+3V3"),
        Trace(40.2, 10.6, 40.2, 14.5, 0.40, "Top", "+3V3"),
        Trace(40.2, 14.5, 43.8, 14.5, 0.40, "Top", "+3V3"),
        # +3V3 Bottom spur strictly at X=48.5, Y=25.0..38.5 (right of +5V X=45.0, left of GND X=52.0)
        Trace(48.5, 25.0, 48.5, 38.5, 0.40, "Bottom", "+3V3"),

        # HEATER_PWM (0.25 mm Top): U1 GPIO15 -> R1 -> Q1 Gate (strictly Y=15.8 between +3V3 Y<=14.5 & +5V Y>=17.0)
        Trace(43.8, 15.8, 22.2, 15.8, 0.25, "Top", "HEATER_PWM"),
        Trace(22.2, 15.8, 22.2, 23.1, 0.25, "Top", "HEATER_PWM"),

        # FAN_PWM (0.25 mm Bottom -> Top): U1 GPIO16 -> R3 -> Q2 Gate
        Trace(43.5, 20.5, 18.5, 20.5, 0.25, "Bottom", "FAN_PWM"),
        Trace(18.5, 20.5, 18.5, 22.8, 0.25, "Top", "FAN_PWM"),
        Trace(18.5, 22.8, 16.5, 22.8, 0.25, "Top", "FAN_PWM"),
        Trace(16.5, 22.8, 16.5, 16.1, 0.25, "Top", "FAN_PWM"),
        Trace(16.5, 16.1, 10.22, 16.1, 0.25, "Top", "FAN_PWM"),

        # TH1_ADC (0.20 mm): Primary NTC 100K J7 -> R5/C6 -> Bottom Y=11.4 -> U1 ADC1
        Trace(10.25, 4.0, 10.25, 9.2, 0.20, "Top", "TH1_ADC"),
        Trace(10.25, 9.2, 11.5, 9.2, 0.20, "Top", "TH1_ADC"),
        Trace(11.5, 9.2, 11.5, 11.4, 0.20, "Top", "TH1_ADC"),
        Trace(11.5, 11.4, 13.5, 11.4, 0.20, "Top", "TH1_ADC"),
        Trace(13.5, 11.4, 43.5, 11.4, 0.20, "Bottom", "TH1_ADC"),

        # TH2_ADC (0.20 mm): Redundant NTC 100K J8 -> R6/C7 -> Bottom Y=13.0 -> U1 ADC2
        Trace(19.25, 4.0, 19.25, 9.2, 0.20, "Top", "TH2_ADC"),
        Trace(19.25, 9.2, 20.5, 9.2, 0.20, "Top", "TH2_ADC"),
        Trace(20.5, 9.2, 20.5, 11.4, 0.20, "Top", "TH2_ADC"),
        Trace(20.5, 11.4, 20.5, 13.0, 0.20, "Top", "TH2_ADC"),
        Trace(20.5, 13.0, 43.5, 13.0, 0.20, "Bottom", "TH2_ADC"),

        # I2C Diameter Sensor Bus (0.20 mm Top): nested L-routes J9 -> R7/R8 -> U1
        Trace(28.5, 5.2, 28.5, 8.4, 0.20, "Top", "I2C_SDA"),
        Trace(28.5, 8.4, 43.5, 8.4, 0.20, "Top", "I2C_SDA"),
        Trace(29.5, 5.2, 29.5, 7.2, 0.20, "Top", "I2C_SCL"),
        Trace(29.5, 7.2, 43.5, 7.2, 0.20, "Top", "I2C_SCL"),

        # Stepper Driver Control (0.25 mm Top): J6 -> U1 bottom pins (X=43.7..51.4, Y=3.6..9.2)
        Trace(46.27, 3.6, 46.27, 9.2, 0.25, "Top", "STEPPER_EN"),
        Trace(48.81, 3.6, 48.81, 9.2, 0.25, "Top", "STEPPER_STEP"),
        Trace(51.35, 3.6, 51.35, 9.2, 0.25, "Top", "STEPPER_DIR"),

        # Hardware E-STOP Tactile Switch IRQ (0.25 mm Bottom): SW1 -> U1 GPIO14
        Trace(4.3, 10.2, 4.3, 14.8, 0.25, "Bottom", "ESTOP_NC"),
        Trace(4.3, 14.8, 43.5, 14.8, 0.25, "Bottom", "ESTOP_NC"),

        # GND Return Backbone (0.80 mm Bottom): upper trunk Y=23.0 + right riser X=52.0 + lower sensor bus Y=6.4
        Trace(6.5, 23.0, 52.0, 23.0, 0.80, "Bottom", "GND"),
        Trace(6.5, 23.0, 6.5, 19.0, 0.60, "Bottom", "GND"),
        Trace(15.04, 23.0, 15.04, 37.5, 0.80, "Bottom", "GND"),
        Trace(52.0, 6.4, 52.0, 38.5, 0.80, "Bottom", "GND"),
        Trace(12.75, 6.4, 52.0, 6.4, 0.60, "Bottom", "GND"),
        Trace(12.75, 6.4, 12.75, 4.0, 0.45, "Bottom", "GND"),
        Trace(21.75, 6.4, 21.75, 4.0, 0.45, "Bottom", "GND"),
        Trace(27.5, 6.4, 27.5, 3.8, 0.45, "Bottom", "GND"),
        Trace(41.19, 6.4, 41.19, 3.6, 0.60, "Bottom", "GND"),
    ]

    vias: list[Via] = [
        Via(54.0, 35.0, 0.70, 0.35, "+24V"),
        Via(27.04, 31.0, 0.70, 0.35, "HEATER_SW"),
        Via(39.8, 25.6, 0.60, 0.30, "+5V"),
        Via(45.0, 37.2, 0.60, 0.30, "+5V"),
        Via(48.5, 25.0, 0.60, 0.30, "+3V3"),
        Via(48.5, 37.2, 0.60, 0.30, "+3V3"),
        Via(43.5, 20.5, 0.60, 0.30, "FAN_PWM"),
        Via(18.5, 20.5, 0.60, 0.30, "FAN_PWM"),
        Via(13.5, 11.4, 0.60, 0.30, "TH1_ADC"),
        Via(43.5, 11.4, 0.60, 0.30, "TH1_ADC"),
        Via(20.5, 13.0, 0.60, 0.30, "TH2_ADC"),
        Via(43.5, 13.0, 0.60, 0.30, "TH2_ADC"),
        Via(4.3, 14.8, 0.60, 0.30, "ESTOP_NC"),
        Via(43.5, 14.8, 0.60, 0.30, "ESTOP_NC"),
        Via(15.04, 23.0, 0.70, 0.35, "GND"),
        Via(26.8, 23.0, 0.70, 0.35, "GND"),
        Via(34.0, 23.0, 0.70, 0.35, "GND"),
        Via(49.8, 23.0, 0.70, 0.35, "GND"),
        Via(52.0, 37.2, 0.60, 0.30, "GND"),
    ]
    for v in vias:
        holes.append(Hole(v.x, v.y, v.drill_d, plated=True, label=f"VIA_{v.net}"))

    # Same-layer different-net trace short-circuit intersection check
    same_layer_trace_crossings = 0
    for i in range(len(traces)):
        t1 = traces[i]
        for j in range(i + 1, len(traces)):
            t2 = traces[j]
            if t1.layer == t2.layer and t1.net != t2.net:
                if _segments_intersect((t1.x1, t1.y1), (t1.x2, t1.y2), (t2.x1, t2.y1), (t2.x2, t2.y2)):
                    same_layer_trace_crossings += 1
                    dfm_issues.append(
                        f"Trace crossing on {t1.layer}: {t1.net} ({t1.x1},{t1.y1})-({t1.x2},{t1.y2}) "
                        f"intersects {t2.net} ({t2.x1},{t2.y1})-({t2.x2},{t2.y2})"
                    )

    # Trace width, drill & pad edge-clearance DFM assertions
    min_trace_actual = min(tr.width for tr in traces)
    min_drill_actual = min(hole.drill_d for hole in holes)
    if min_trace_actual < MIN_TRACE_SPEC_MM:
        dfm_issues.append(f"Min trace {min_trace_actual:.3f}mm < {MIN_TRACE_SPEC_MM}mm")
    if min_drill_actual < MIN_DRILL_SPEC_MM:
        dfm_issues.append(f"Min drill {min_drill_actual:.3f}mm < {MIN_DRILL_SPEC_MM}mm")
    for p in pads:
        if p.edge_launch:
            continue
        if (
            p.x - p.w / 2.0 < MIN_EDGE_CLEARANCE_MM
            or p.x + p.w / 2.0 > w - MIN_EDGE_CLEARANCE_MM
            or p.y - p.h / 2.0 < MIN_EDGE_CLEARANCE_MM
            or p.y + p.h / 2.0 > h - MIN_EDGE_CLEARANCE_MM
        ):
            dfm_issues.append(f"Pad at ({p.x:.2f},{p.y:.2f}) violates {MIN_EDGE_CLEARANCE_MM}mm edge clearance")

    assembly_sides = sorted({item["layer"] for item in placements})
    if assembly_sides != ["Top"]:
        dfm_issues.append(f"Expected 100% Top-only Economic PCBA, found layers {assembly_sides}")

    if dfm_issues:
        raise ValueError("Filament-0 PCB DFM check failed: " + "; ".join(dfm_issues))

    # Render all 7 RS-274X Gerber layers + Excellon 2 drill
    f_cu = GerberWriter(file_function="Copper,L1,Top")
    b_cu = GerberWriter(file_function="Copper,L2,Bot")
    f_mask = GerberWriter(file_function="Soldermask,Top", polarity="Negative")
    b_mask = GerberWriter(file_function="Soldermask,Bot", polarity="Negative")
    f_silk = GerberWriter(file_function="Legend,Top")
    b_silk = GerberWriter(file_function="Legend,Bot")
    edge = GerberWriter(file_function="Profile,NP")

    outline = _board_outline_points(w, h, CORNER_CHAMFER_MM)
    edge.draw_polyline(outline, 0.15, closed=True)

    for tr in traces:
        target = f_cu if tr.layer == "Top" else b_cu
        target.draw_line(tr.x1, tr.y1, tr.x2, tr.y2, tr.width)

    for v in vias:
        f_cu.flash_circle(v.x, v.y, v.outer_d)
        b_cu.flash_circle(v.x, v.y, v.outer_d)

    for p in pads:
        if p.layer in ("Top", "Both"):
            if p.shape == "circle":
                f_cu.flash_circle(p.x, p.y, p.w)
                f_mask.flash_circle(p.x, p.y, p.w + 2 * MASK_EXPANSION_MM)
            else:
                f_cu.flash_rect(p.x, p.y, p.w, p.h)
                f_mask.flash_rect(p.x, p.y, p.w + 2 * MASK_EXPANSION_MM, p.h + 2 * MASK_EXPANSION_MM)
        if p.layer in ("Bottom", "Both"):
            if p.shape == "circle":
                b_cu.flash_circle(p.x, p.y, p.w)
                b_mask.flash_circle(p.x, p.y, p.w + 2 * MASK_EXPANSION_MM)
            else:
                b_cu.flash_rect(p.x, p.y, p.w, p.h)
                b_mask.flash_rect(p.x, p.y, p.w + 2 * MASK_EXPANSION_MM, p.h + 2 * MASK_EXPANSION_MM)

    # Silkscreen component outlines, Pin-1 dots, and engineering legends
    for item in placements:
        fp = FOOTPRINTS[item["footprint"]]
        cw, ch = _rotate_rect_wh(fp.courtyard_w, fp.courtyard_h, item["rotation_deg"])
        cx, cy = item["mid_x_mm"], item["mid_y_mm"]
        silk = f_silk if item["layer"] == "Top" else b_silk
        silk.draw_polyline(
            [
                (cx - cw / 2.0, cy - ch / 2.0),
                (cx + cw / 2.0, cy - ch / 2.0),
                (cx + cw / 2.0, cy + ch / 2.0),
                (cx - cw / 2.0, cy + ch / 2.0),
            ],
            0.15,
            closed=True,
        )
        silk.flash_circle(cx - cw / 2.0 + 0.55, cy + ch / 2.0 - 0.55, 0.35)

    f_silk.draw_text("FILAMENT-0 24V", 40.5, 35.8, height=0.85, stroke=0.15)
    f_silk.draw_text("24V", 40.1, 40.2, height=0.80, stroke=0.15)
    f_silk.draw_text("5V", 44.1, 40.2, height=0.80, stroke=0.15)
    f_silk.draw_text("3V3", 47.1, 40.2, height=0.80, stroke=0.15)
    f_silk.draw_text("GND", 50.6, 40.2, height=0.80, stroke=0.15)
    f_silk.draw_text("TH1", 9.8, 0.7, height=0.75, stroke=0.14)
    f_silk.draw_text("TH2", 18.8, 0.7, height=0.75, stroke=0.14)
    f_silk.draw_text("DIA", 27.6, 0.7, height=0.75, stroke=0.14)
    f_silk.draw_text("STEPPER", 40.5, 0.7, height=0.75, stroke=0.14)
    b_silk.draw_text("24V DC ONLY - MAX 48V", 12.0, 20.0, height=1.1, stroke=0.16)
    b_silk.draw_text("ERC REVIEW REQUIRED", 13.5, 16.5, height=0.95, stroke=0.15)

    gerber_files: dict[str, str] = {
        "rwc_filament0-F_Cu.gtl": f_cu.render(),
        "rwc_filament0-B_Cu.gbl": b_cu.render(),
        "rwc_filament0-F_Mask.gts": f_mask.render(),
        "rwc_filament0-B_Mask.gbs": b_mask.render(),
        "rwc_filament0-F_SilkS.gto": f_silk.render(),
        "rwc_filament0-B_SilkS.gbo": b_silk.render(),
        "rwc_filament0-Edge_Cuts.gm1": edge.render(),
    }
    for fname, content in gerber_files.items():
        _verify_gerber_syntax(fname, content)

    # Verify exact Edge_Cuts Gerber bounding box == 62.0 x 42.0 mm
    min_x, max_x, min_y, max_y = parse_gerber_bounds_mm(gerber_files["rwc_filament0-Edge_Cuts.gm1"])
    if abs((max_x - min_x) - w) > 1e-4 or abs((max_y - min_y) - h) > 1e-4:
        raise ValueError(
            f"Edge_Cuts bounds ({max_x - min_x:.4f} x {max_y - min_y:.4f} mm) != {w} x {h} mm"
        )

    drill_text = render_excellon_drill(holes)
    if not drill_text.startswith("M48") or not drill_text.strip().endswith("M30"):
        raise ValueError("Excellon drill file failed syntax check")

    # Deterministic gerbers_jlc.zip
    zip_buf = io.BytesIO()
    with zipfile.ZipFile(zip_buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        all_cam = {**gerber_files, "rwc_filament0.drl": drill_text}
        for name in sorted(all_cam.keys()):
            zi = zipfile.ZipInfo(name, date_time=DETERMINISTIC_ZIP_DT)
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = 0o644 << 16
            zf.writestr(zi, all_cam[name].encode("utf-8"))
    gerber_zip_bytes = zip_buf.getvalue()

    # CSV-injection-safe JLCPCB BOM & CPL
    bom_buf = io.StringIO()
    bw = csv.writer(bom_buf, lineterminator="\n")
    bw.writerow(["Comment", "Designator", "Footprint", "LCSC Part #"])
    for item in placements:
        bw.writerow(
            [
                _csv_safe(item["comment"]),
                _csv_safe(item["designator"]),
                _csv_safe(item["footprint"]),
                _csv_safe(item["lcsc_part"]).upper(),
            ]
        )
    bom_bytes = bom_buf.getvalue().encode("utf-8")

    cpl_buf = io.StringIO()
    cw_writer = csv.writer(cpl_buf, lineterminator="\n")
    cw_writer.writerow(["Designator", "Mid X", "Mid Y", "Layer", "Rotation"])
    for item in placements:
        cw_writer.writerow(
            [
                _csv_safe(item["designator"]),
                f"{item['mid_x_mm']:.3f}mm",
                f"{item['mid_y_mm']:.3f}mm",
                _csv_safe(item["layer"]),
                f"{item['rotation_deg']:.1f}",
            ]
        )
    cpl_bytes = cpl_buf.getvalue().encode("utf-8")

    kicad_bytes = _render_kicad_pcb(
        w=w,
        h=h,
        outline=outline,
        placements=placements,
        traces=traces,
        vias=vias,
        holes=holes,
    ).encode("utf-8")

    svg_top_bytes = _render_svg_preview(
        side="Top",
        w=w,
        h=h,
        outline=outline,
        pads=pads,
        traces=traces,
        vias=vias,
        holes=holes,
        placements=placements,
    ).encode("utf-8")
    svg_bot_bytes = _render_svg_preview(
        side="Bottom",
        w=w,
        h=h,
        outline=outline,
        pads=pads,
        traces=traces,
        vias=vias,
        holes=holes,
        placements=placements,
    ).encode("utf-8")

    out_dir.mkdir(parents=True, exist_ok=True)
    outputs: list[tuple[str, str, str, str, bytes]] = [
        (
            "filament0_pcb_gerbers",
            "RWC Filament-0 24V 2-Layer Controller PCB Gerbers & Excellon Drill",
            "gerbers_jlc.zip",
            "application/zip",
            gerber_zip_bytes,
        ),
        (
            "filament0_pcb_bom",
            "RWC Filament-0 24V Controller JLCPCB SMT BOM (Top-Only Economic PCBA)",
            "bom_jlc.csv",
            "text/csv",
            bom_bytes,
        ),
        (
            "filament0_pcb_cpl",
            "RWC Filament-0 24V Controller JLCPCB SMT CPL (Top-Only Economic PCBA)",
            "cpl_jlc.csv",
            "text/csv",
            cpl_bytes,
        ),
        (
            "filament0_pcb_top_svg",
            "RWC Filament-0 24V Controller PCB Top Layer 2D Preview (SVG)",
            "filament0_pcb_top.svg",
            "image/svg+xml",
            svg_top_bytes,
        ),
        (
            "filament0_pcb_bottom_svg",
            "RWC Filament-0 24V Controller PCB Bottom Layer 2D Preview (SVG)",
            "filament0_pcb_bottom.svg",
            "image/svg+xml",
            svg_bot_bytes,
        ),
        (
            "filament0_pcb_kicad",
            "RWC Filament-0 24V Controller Editable KiCad 8 Board File",
            "rwc_filament0.kicad_pcb",
            "application/octet-stream",
            kicad_bytes,
        ),
    ]

    bounds_3d = [w, h, BOARD_THICKNESS_MM]
    rwap_artifacts: list[dict[str, Any]] = []
    for art_id, display_name, fname, content_type, raw in outputs:
        _atomic_write_bytes(out_dir / fname, raw)
        rwap_artifacts.append(
            {
                "schema": "rwap.physical_artifact.v1",
                "artifact_id": art_id,
                "display_name": display_name,
                "representation_class": "physical_truth",
                "is_non_physical_metaphor": False,
                "truth_layer": "gerber_2d_cam",
                "verification_state": "DESIGN_CAD",
                "sha256": _sha256_bytes(raw),
                "bounds_mm": bounds_3d,
                "filename": fname,
                "content_type": content_type,
                "bytes": len(raw),
                "layers": 2,
                "dfm_passed": True,
                "provenance": {
                    "source": "hardware/filament-0/compile_filament0_pcb.py",
                    "generator": "hardware/filament-0/compile_filament0_pcb.py",
                    "generated_at": generated_at,
                    "node_id": device_id,
                },
            }
        )

    manifest: dict[str, Any] = {
        "ok": True,
        "schema": "rwap.catalog.v1",
        "catalog_id": "rwc-filament-0-pcb-v0.1",
        "device_id": device_id,
        "version": version,
        "generated_at": generated_at,
        "truth_layer": "gerber_2d_cam",
        "verification_state": "DESIGN_CAD",
        "engineering_status": "BENCH_PROTOTYPE_ERC_REVIEW_REQUIRED",
        "jlc_economic_pcba_eligible": assembly_sides == ["Top"],
        "max_voltage_v": max_voltage_v,
        "same_layer_trace_crossings": same_layer_trace_crossings,
        "courtyard_collisions": courtyard_collisions,
        "board_mm": {
            "width": w,
            "height": h,
            "layers": 2,
            "thickness_mm": BOARD_THICKNESS_MM,
        },
        "dfm": {
            "passed": True,
            "outline_closed": True,
            "edge_cuts_bounds_mm": [round(max_x - min_x, 4), round(max_y - min_y, 4)],
            "courtyard_collisions": courtyard_collisions,
            "same_layer_trace_crossings": same_layer_trace_crossings,
            "assembly_sides": assembly_sides,
            "jlc_economic_pcba_eligible": assembly_sides == ["Top"],
            "min_trace_mm": min_trace_actual,
            "min_drill_mm": min_drill_actual,
            "min_edge_clearance_mm": MIN_EDGE_CLEARANCE_MM,
            "component_count": len(placements),
            "pad_count": len(pads),
            "trace_count": len(traces),
            "via_count": len(vias),
            "drill_hits": len(holes),
            "gerber_layers": sorted([*gerber_files.keys(), "rwc_filament0.drl"]),
        },
        "artifacts": rwap_artifacts,
    }
    manifest_bytes = (json.dumps(manifest, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    _atomic_write_bytes(out_dir / "filament0_pcb_manifest.json", manifest_bytes)
    return manifest


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Compile JLCPCB-ready 62x42 mm 24V RS-274X Gerber/Drill/BOM/CPL pack for RWC Filament-0."
    )
    ap.add_argument("--out-dir", type=pathlib.Path, required=True, help="Output directory for CAM artifacts")
    ap.add_argument("--spec", type=pathlib.Path, default=None, help="Optional path to filament0_spec.json")
    ap.add_argument(
        "--generated-at",
        default=DETERMINISTIC_GENERATED_AT,
        help="UTC timestamp (YYYY-MM-DDTHH:MM:SSZ) for reproducible RWAP v1 manifest",
    )
    args = ap.parse_args(argv)
    manifest = compile_filament0_pcb(
        args.out_dir,
        spec_path=args.spec,
        generated_at=args.generated_at,
    )
    print(json.dumps(manifest, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
