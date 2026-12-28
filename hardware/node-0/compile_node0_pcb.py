#!/usr/bin/env python3
"""Pure-stdlib 2-Layer PCB Gerber (RS-274X) + Excellon Drill + JLC BOM/CPL Compiler for RWC Node-0.

Compiles a factory-uploadable JLCPCB / SMT manufacturing pack from `hardware/node-0/node0_spec.json`
with zero external KiCad/EDA dependencies:
  - Standard RS-274X Gerber X2 files (`%FSLAX46Y46*%`, `%MOMM*%`, `%TF.FileFunction,...*%`):
      * `rwc_node0-F_Cu.gtl`     (Top copper pads, thermal pads & power/signal traces)
      * `rwc_node0-B_Cu.gbl`     (Bottom copper pads, AS5600 bottom mount & GND/I2C routing)
      * `rwc_node0-F_Mask.gts`   (Top soldermask openings, +0.05 mm expansion)
      * `rwc_node0-B_Mask.gbs`   (Bottom soldermask openings, +0.05 mm expansion)
      * `rwc_node0-F_SilkS.gto`  (Top silkscreen outlines, Pin-1 dots & reference legends)
      * `rwc_node0-B_SilkS.gbo`  (Bottom silkscreen outlines & AS5600 magnet-axis reticle)
      * `rwc_node0-Edge_Cuts.gm1`(Closed 54.0 x 38.0 mm chamfered board outline)
  - Standard Excellon 2 drill file (`rwc_node0.drl`) with 4x M2.5 NPTH mounting holes
    matching `compile_node0_enclosure.py`, THT header pins, and 0.30 mm stitched vias
  - Deterministic `gerbers_jlc.zip` ready for direct upload to JLCPCB / PCBWay / OSHPark
  - CSV-injection-safe JLCPCB `bom_jlc.csv` & `cpl_jlc.csv`
  - Editable KiCad 8 `.kicad_pcb` S-expression board file (`rwc_node0.kicad_pcb`)
  - Visual SVG board renders (`preview_top.svg`, `preview_bottom.svg`)
  - Built-in DFM geometry verifier (closed outline, edge clearance >= 0.30 mm, min trace >= 0.15 mm,
    min drill >= 0.30 mm, zero same-layer courtyard collisions, 100% BOM<->CPL parity)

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
import secrets
import sys
import zipfile
from dataclasses import dataclass
from typing import Any
from xml.sax.saxutils import escape as xml_escape

sys.dont_write_bytecode = True

HERE = pathlib.Path(__file__).resolve().parent

BOARD_W_MM = 54.0
BOARD_H_MM = 38.0
CORNER_CHAMFER_MM = 1.0
MASK_EXPANSION_MM = 0.05
MIN_TRACE_SPEC_MM = 0.15
MIN_DRILL_SPEC_MM = 0.30
MIN_EDGE_CLEARANCE_MM = 0.30

# Fixed deterministic ZIP timestamp (2026-12-28 00:00:00) for reproducible SHA-256 digests.
DETERMINISTIC_ZIP_DT = (2026, 12, 28, 0, 0, 0)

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
    antenna_keepout: tuple[float, float, float, float] | None = None  # local (x0, y0, x1, y1)


def _build_footprint_library() -> dict[str, FootprintSpec]:
    """IPC-7351 / manufacturer-nominal footprints for Node-0 components."""
    lib: dict[str, FootprintSpec] = {}

    # 1) ESP32-S3-WROOM-1 (18.0 x 25.5 mm module, rotated horizontally inside +X bay:
    #    local +X is antenna end, pads along top/bottom/left edges + 3x3 thermal GND pad array).
    esp_pads: list[tuple[float, float, float, float, str, float]] = []
    # Left edge (12 pins along Y, pitch 1.27 mm)
    for i in range(12):
        dy = (i - 5.5) * 1.27
        esp_pads.append((-8.2, dy, 1.5, 0.85, "rect", 0.0))
    # Top & Bottom edges (10 pins each along X, avoiding +X antenna keepout zone x > +3.5)
    for i in range(10):
        dx = -7.0 + i * 1.15
        esp_pads.append((dx, 11.8, 0.75, 1.5, "rect", 0.0))
        esp_pads.append((dx, -11.8, 0.75, 1.5, "rect", 0.0))
    # 3x3 central thermal ground pads
    for ix in (-1, 0, 1):
        for iy in (-1, 0, 1):
            esp_pads.append((-2.2 + ix * 1.8, iy * 1.8, 1.2, 1.2, "rect", 0.0))
    lib["ESP32-S3-WROOM-1"] = FootprintSpec(
        courtyard_w=17.6,
        courtyard_h=25.0,
        pads=esp_pads,
        antenna_keepout=(3.5, -9.0, 8.8, 9.0),
    )

    # 2) SOIC-8 (AS5600) & SOIC-8-EP (MP1584EN)
    soic8_pads: list[tuple[float, float, float, float, str, float]] = []
    for i in range(4):
        dy = (1.5 - i) * 1.27
        soic8_pads.append((-2.45, dy, 1.55, 0.65, "rect", 0.0))
        soic8_pads.append((2.45, dy, 1.55, 0.65, "rect", 0.0))
    lib["SOIC-8"] = FootprintSpec(courtyard_w=6.6, courtyard_h=5.2, pads=soic8_pads)
    lib["SOIC-8-EP"] = FootprintSpec(
        courtyard_w=6.6,
        courtyard_h=5.2,
        pads=soic8_pads + [(0.0, 0.0, 2.4, 3.2, "rect", 0.0)],
    )

    # 3) ESSOP-10 (CH224K USB-C PD 12V sink)
    essop10_pads: list[tuple[float, float, float, float, str, float]] = []
    for i in range(5):
        dy = (2.0 - i) * 1.0
        essop10_pads.append((-2.6, dy, 1.45, 0.55, "rect", 0.0))
        essop10_pads.append((2.6, dy, 1.45, 0.55, "rect", 0.0))
    essop10_pads.append((0.0, 0.0, 2.2, 3.2, "rect", 0.0))
    lib["ESSOP-10"] = FootprintSpec(courtyard_w=6.8, courtyard_h=5.4, pads=essop10_pads)

    # 4) SOT-23-8 (INA219)
    sot23_8_pads: list[tuple[float, float, float, float, str, float]] = []
    for i in range(4):
        dy = (1.5 - i) * 0.65
        sot23_8_pads.append((-1.35, dy, 1.0, 0.4, "rect", 0.0))
        sot23_8_pads.append((1.35, dy, 1.0, 0.4, "rect", 0.0))
    lib["SOT-23-8"] = FootprintSpec(courtyard_w=4.0, courtyard_h=3.2, pads=sot23_8_pads)

    # 5) SOT-23-5 (SN74LVC1G125)
    lib["SOT-23-5"] = FootprintSpec(
        courtyard_w=3.8,
        courtyard_h=3.2,
        pads=[
            (-1.3, 0.95, 1.0, 0.55, "rect", 0.0),
            (-1.3, 0.0, 1.0, 0.55, "rect", 0.0),
            (-1.3, -0.95, 1.0, 0.55, "rect", 0.0),
            (1.3, -0.95, 1.0, 0.55, "rect", 0.0),
            (1.3, 0.95, 1.0, 0.55, "rect", 0.0),
        ],
    )

    # 6) SOT-223 (AMS1117-3.3 LDO)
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

    # 7) USB-C 16-pin receptacle (edge-mounted along -X edge)
    usbc_pads: list[tuple[float, float, float, float, str, float]] = [
        # 4 shield mounting posts (THT oval/round approximated as 1.6 mm pad, 0.85 mm drill)
        (-1.8, 4.3, 1.6, 1.6, "circle", 0.85),
        (-1.8, -4.3, 1.6, 1.6, "circle", 0.85),
        (1.8, 4.3, 1.6, 1.6, "circle", 0.85),
        (1.8, -4.3, 1.6, 1.6, "circle", 0.85),
    ]
    for i in range(12):
        dy = (i - 5.5) * 0.55
        usbc_pads.append((2.4, dy, 1.3, 0.32, "rect", 0.0))
    lib["USB-C-16P"] = FootprintSpec(courtyard_w=7.2, courtyard_h=9.6, pads=usbc_pads, edge_launch=True)

    # 8) JST-XH-3P (2.54 mm / 2.5 mm 3-pin Bus Servo port: GND / 12V / DATA)
    lib["JST-XH-3P"] = FootprintSpec(
        courtyard_w=9.8,
        courtyard_h=5.6,
        pads=[
            (-2.5, 0.0, 1.7, 1.7, "circle", 0.90),
            (0.0, 0.0, 1.7, 1.7, "circle", 0.90),
            (2.5, 0.0, 1.7, 1.7, "circle", 0.90),
        ],
    )

    # 9) SH1.0-4P (4-pin Qwiic I2C header: GND / 3V3 / SDA / SCL)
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

    # 10) Passives & power discretes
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
    lib["R_2512"] = FootprintSpec(
        courtyard_w=6.8,
        courtyard_h=3.6,
        pads=[(-2.8, 0.0, 1.4, 3.2, "rect", 0.0), (2.8, 0.0, 1.4, 3.2, "rect", 0.0)],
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
    lib["TP_1.5mm"] = FootprintSpec(
        courtyard_w=1.8,
        courtyard_h=1.8,
        pads=[(0.0, 0.0, 1.5, 1.5, "circle", 0.0)],
    )
    return lib


FOOTPRINTS = _build_footprint_library()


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

    def __init__(self, *, file_function: str, polarity: str = "Positive", part_title: str = "RWC Node-0 v0.1") -> None:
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

    def draw_text(self, text: str, x: float, y: float, *, height: float = 1.1, stroke: float = 0.16) -> None:
        cursor = x
        char_w = height * 0.68
        advance = height * 1.06
        for ch in text.upper():
            segs = STROKE_FONT.get(ch, [])
            for (ax, ay), (bx, by) in segs:
                self.draw_line(cursor + ax * char_w, y + ay * height, cursor + bx * char_w, y + by * height, stroke)
            cursor += advance

    def render(self) -> str:
        lines = [
            f"G04 {self.part_title} — {self.file_function}*",
            "%TF.GenerationSoftware,RealWorldClaw,compile_node0_pcb,0.1.0*%",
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
        "; RealWorldClaw Node-0 v0.1 Excellon Drill (PTH + NPTH)",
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
    lines = [
        '(kicad_pcb (version 20240108) (generator "rwc_compile_node0_pcb")',
        "  (general (thickness 1.6))",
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
        '  (net 0 "")',
        '  (net 1 "GND")',
        '  (net 2 "+12V")',
        '  (net 3 "+5V")',
        '  (net 4 "+3V3")',
        '  (net 5 "I2C_SDA")',
        '  (net 6 "I2C_SCL")',
        '  (net 7 "SERVO_DATA")',
    ]
    net_ids = {"": 0, "GND": 1, "+12V": 2, "+5V": 3, "+3V3": 4, "I2C_SDA": 5, "I2C_SCL": 6, "SERVO_DATA": 7}

    # Board outline (Y inverted to KiCad screen coords: y_k = h - y)
    for i in range(len(outline)):
        x1, y1 = outline[i]
        x2, y2 = outline[(i + 1) % len(outline)]
        lines.append(
            f'  (gr_line (start {x1:.3f} {h - y1:.3f}) (end {x2:.3f} {h - y2:.3f}) (stroke (width 0.15) (type solid)) (layer "Edge.Cuts"))'
        )

    for p in placements:
        layer = "F.Cu" if p["layer"] == "Top" else "B.Cu"
        fp_name = str(p["footprint"])
        des = str(p["designator"])
        val = str(p.get("comment") or des)
        x = float(p["mid_x_mm"])
        y = h - float(p["mid_y_mm"])
        rot = float(p.get("rotation_deg", 0.0))
        lines.append(f'  (footprint "RWC:{fp_name}" (layer "{layer}") (at {x:.3f} {y:.3f} {rot:.1f})')
        lines.append(f'    (property "Reference" "{des}" (at 0 -1.5 0) (layer "{"F.SilkS" if layer == "F.Cu" else "B.SilkS"}"))')
        lines.append(f'    (property "Value" "{val}" (at 0 1.5 0) (layer "{"F.Fab" if layer == "F.Cu" else "B.Fab"}"))')
        spec = FOOTPRINTS.get(fp_name)
        if spec:
            for idx, (dx, dy, pw, ph, shape, drill) in enumerate(spec.pads, start=1):
                ptype = "thru_hole" if drill > 0 else "smd"
                pshape = "circle" if shape == "circle" else "rect"
                layers_str = '"*.Cu" "*.Mask"' if drill > 0 else (f'"{layer}" "{"F.Mask" if layer == "F.Cu" else "B.Mask"}"')
                drill_str = f" (drill {drill:.3f})" if drill > 0 else ""
                lines.append(
                    f'    (pad "{idx}" {ptype} {pshape} (at {dx:.3f} {-dy:.3f}) (size {pw:.3f} {ph:.3f}){drill_str} (layers {layers_str}))'
                )
        lines.append("  )")

    for tr in traces:
        layer = "F.Cu" if tr.layer == "Top" else "B.Cu"
        nid = net_ids.get(tr.net, 0)
        lines.append(
            f'  (segment (start {tr.x1:.3f} {h - tr.y1:.3f}) (end {tr.x2:.3f} {h - tr.y2:.3f}) (width {tr.width:.3f}) (layer "{layer}") (net {nid}))'
        )

    for v in vias:
        nid = net_ids.get(v.net, 0)
        lines.append(
            f'  (via (at {v.x:.3f} {h - v.y:.3f}) (size {v.outer_d:.3f}) (drill {v.drill_d:.3f}) (layers "F.Cu" "B.Cu") (net {nid}))'
        )

    for idx, hole in enumerate(holes, start=1):
        if not hole.plated:
            lines.append(
                f'  (footprint "MountingHole:M2.5" (layer "F.Cu") (at {hole.x:.3f} {h - hole.y:.3f})'
                f' (pad "{idx}" np_thru_hole circle (at 0 0) (size {hole.drill_d:.3f} {hole.drill_d:.3f}) (drill {hole.drill_d:.3f}) (layers "*.Cu" "*.Mask")))'
            )

    lines.append(")")
    return "\n".join(lines) + "\n"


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
    """Generate a high-contrast engineering SVG preview of the Top or Bottom PCB layer."""
    scale = 12.0
    pad_px = 28.0
    svg_w = w * scale + pad_px * 2
    svg_h = h * scale + pad_px * 2

    def tx(x_mm: float) -> float:
        return pad_px + (x_mm if side == "Top" else (w - x_mm)) * scale

    def ty(y_mm: float) -> float:
        return pad_px + (h - y_mm) * scale

    pts_str = " ".join(f"{tx(x):.1f},{ty(y):.1f}" for x, y in outline)
    elems = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {svg_w:.1f} {svg_h:.1f}" width="{svg_w:.0f}" height="{svg_h:.0f}">',
        '<rect width="100%" height="100%" fill="#0E1114"/>',
        f'<polygon points="{pts_str}" fill="#143D29" stroke="#FF5416" stroke-width="2"/>',
        f'<text x="{pad_px}" y="19" fill="#F4F1EA" font-family="monospace" font-size="13" font-weight="700">'
        f'RWC NODE-0 PCB v0.1 · {side.upper()} LAYER ({w:.0f}x{h:.0f}mm · 2L FR-4)</text>',
    ]
    for tr in traces:
        if tr.layer != side:
            continue
        col = "#D97706" if tr.net in ("+12V", "+5V") else ("#38BDF8" if tr.net == "+3V3" else "#22C55E")
        elems.append(
            f'<line x1="{tx(tr.x1):.1f}" y1="{ty(tr.y1):.1f}" x2="{tx(tr.x2):.1f}" y2="{ty(tr.y2):.1f}" '
            f'stroke="{col}" stroke-width="{max(1.5, tr.width * scale):.1f}" stroke-linecap="round" opacity="0.88"/>'
        )
    for p in pads:
        if p.layer not in (side, "Both"):
            continue
        if p.shape == "circle":
            elems.append(
                f'<circle cx="{tx(p.x):.1f}" cy="{ty(p.y):.1f}" r="{p.w * scale / 2:.1f}" fill="#EAB308" stroke="#92400E" stroke-width="0.6"/>'
            )
        else:
            rw = p.w * scale
            rh = p.h * scale
            elems.append(
                f'<rect x="{tx(p.x) - rw / 2:.1f}" y="{ty(p.y) - rh / 2:.1f}" width="{rw:.1f}" height="{rh:.1f}" fill="#EAB308" opacity="0.92"/>'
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
            f'fill="#0E1114" stroke="#F4F1EA" stroke-width="1.2"/>'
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
            f'<rect x="{cx - cw * scale / 2:.1f}" y="{cy - ch * scale / 2:.1f}" width="{cw * scale:.1f}" height="{ch * scale:.1f}" '
            f'fill="none" stroke="#F4F1EA" stroke-width="1" stroke-dasharray="3,2" opacity="0.72"/>'
        )
        elems.append(
            f'<text x="{cx:.1f}" y="{cy + 3.5:.1f}" text-anchor="middle" fill="#F4F1EA" font-family="monospace" font-size="10" font-weight="700">'
            f'{xml_escape(str(item["designator"]))}</text>'
        )
    elems.append("</svg>\n")
    return "\n".join(elems)


def _atomic_write_bytes(path: pathlib.Path, data: bytes, mode: int = 0o644) -> None:
    tmp = path.parent / f".{path.name}.{secrets.token_hex(4)}.tmp"
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode)
    try:
        os.write(fd, data)
        os.fsync(fd)
    finally:
        os.close(fd)
    os.replace(tmp, path)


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


def compile_node0_pcb(
    out_dir: pathlib.Path,
    *,
    spec_path: pathlib.Path | None = None,
) -> dict[str, Any]:
    """Compile complete JLCPCB-uploadable 2-layer Gerber/Drill/BOM/CPL/KiCad pack for Node-0."""
    spec_file = spec_path or (HERE / "node0_spec.json")
    spec = json.loads(spec_file.read_text(encoding="utf-8"))
    pcb = spec["controller_pcb"]
    w = float(pcb.get("width_mm", BOARD_W_MM))
    h = float(pcb.get("height_mm", BOARD_H_MM))

    bom: list[dict[str, Any]] = list(pcb.get("bom") or [])
    cpl: list[dict[str, Any]] = list(pcb.get("cpl") or [])
    bom_by_des = {str(r["designator"]).strip(): r for r in bom}
    cpl_by_des = {str(r["designator"]).strip(): r for r in cpl}

    # Check 100% BOM <-> CPL parity
    bom_only = sorted(set(bom_by_des) - set(cpl_by_des))
    cpl_only = sorted(set(cpl_by_des) - set(bom_by_des))
    if bom_only or cpl_only:
        raise ValueError(f"BOM/CPL designator mismatch: bom_only={bom_only}, cpl_only={cpl_only}")

    placements: list[dict[str, Any]] = []
    for des in sorted(cpl_by_des.keys()):
        b = bom_by_des[des]
        c = cpl_by_des[des]
        placements.append(
            {
                "designator": des,
                "comment": b["comment"],
                "footprint": b["footprint"],
                "lcsc_part": b.get("lcsc_part", ""),
                "mid_x_mm": float(c["mid_x_mm"]),
                "mid_y_mm": float(c["mid_y_mm"]),
                "layer": str(c.get("layer", "Top")),
                "rotation_deg": float(c.get("rotation_deg", 0.0)),
            }
        )

    # 4 corner M2.5 mounting holes (NPTH 2.70 mm) matching Node-0 enclosure standoffs
    holes: list[Hole] = [
        Hole(3.5, 3.5, 2.70, plated=False, label="H1_M2.5"),
        Hole(w - 3.5, 3.5, 2.70, plated=False, label="H2_M2.5"),
        Hole(3.5, h - 3.5, 2.70, plated=False, label="H3_M2.5"),
        Hole(w - 3.5, h - 3.5, 2.70, plated=False, label="H4_M2.5"),
    ]

    # Expand footprints to absolute pads + verify courtyards & clearances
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
            if x0 < MIN_EDGE_CLEARANCE_MM or x1 > w - MIN_EDGE_CLEARANCE_MM or y0 < MIN_EDGE_CLEARANCE_MM or y1 > h - MIN_EDGE_CLEARANCE_MM:
                dfm_issues.append(f"Component {des} courtyard ({x0:.2f}..{x1:.2f}, {y0:.2f}..{y1:.2f}) violates {MIN_EDGE_CLEARANCE_MM}mm board edge clearance")
        courtyards[layer].append((des, x0, y0, x1, y1))

        for dx, dy, pw, ph, shape, drill in fp.pads:
            rx, ry = _rotate_pt(dx, dy, rot)
            rw, rh = _rotate_rect_wh(pw, ph, rot)
            px, py = cx + rx, cy + ry
            pad_layer = "Both" if drill > 0 else layer
            pads.append(Pad(px, py, rw, rh, shape=shape, layer=pad_layer, drill=drill, edge_launch=fp.edge_launch))
            if drill > 0:
                holes.append(Hole(px, py, drill, plated=True, label=f"{des}_PIN"))

    # Add 4 Top-layer multimeter bring-up test pads (TP1=+12V, TP2=+5V, TP3=+3V3, TP4=GND)
    test_pads = [
        ("TP1_12V", 36.5, 35.0, "+12V"),
        ("TP2_5V", 39.5, 35.0, "+5V"),
        ("TP3_3V3", 42.5, 35.0, "+3V3"),
        ("TP4_GND", 45.5, 35.0, "GND"),
    ]
    for tp_name, tx, ty, net in test_pads:
        pads.append(Pad(tx, ty, 1.5, 1.5, shape="circle", layer="Top", net=net))
        courtyards["Top"].append((tp_name, tx - 0.9, ty - 0.9, tx + 0.9, ty + 0.9))

    # Same-layer courtyard collision check + mounting hole keepout check
    for layer_name, boxes in courtyards.items():
        for i in range(len(boxes)):
            d1, ax0, ay0, ax1, ay1 = boxes[i]
            for j in range(i + 1, len(boxes)):
                d2, bx0, by0, bx1, by1 = boxes[j]
                if ax0 < bx1 and ax1 > bx0 and ay0 < by1 and ay1 > by0:
                    dfm_issues.append(f"Same-layer courtyard collision on {layer_name}: {d1} overlaps {d2}")
            for hole in holes:
                if hole.plated:
                    continue
                r = hole.drill_d / 2.0 + 0.9  # M2.5 screw head / standoff radius
                if ax0 < hole.x + r and ax1 > hole.x - r and ay0 < hole.y + r and ay1 > hole.y - r:
                    dfm_issues.append(f"Component {d1} ({layer_name}) encroaches on mounting hole {hole.label}")

    # Non-crossing Manhattan power & signal reference routing (avoiding ESP32 +X antenna keepout x > 47.5)
    traces: list[Trace] = [
        # +12V PD trunk on Top (0.60 mm): J1 -> U4 -> R1 -> U2 -> J2 & U5
        Trace(6.4, 19.0, 9.0, 19.0, 0.60, "Top", "+12V"),
        Trace(11.5, 16.0, 11.5, 11.3, 0.60, "Top", "+12V"),
        Trace(14.3, 9.5, 18.0, 9.5, 0.60, "Top", "+12V"),
        Trace(18.0, 9.5, 18.0, 4.2, 0.60, "Top", "+12V"),
        Trace(11.5, 22.0, 11.5, 29.5, 0.60, "Top", "+12V"),
        Trace(12.5, 29.5, 15.0, 29.5, 0.60, "Top", "+12V"),
        # +12V Bottom spur to TP1 along upper rail y=36.2 (zero crossing)
        Trace(17.5, 32.8, 17.5, 36.2, 0.45, "Bottom", "+12V"),
        Trace(17.5, 36.2, 36.5, 36.2, 0.45, "Bottom", "+12V"),
        Trace(36.5, 36.2, 36.5, 35.0, 0.45, "Bottom", "+12V"),
        # +5V buck output on Top (0.60 mm): U5 -> L1 -> C2 & U7 IN
        Trace(20.0, 28.5, 22.5, 28.5, 0.60, "Top", "+5V"),
        Trace(24.5, 31.0, 24.5, 34.5, 0.50, "Top", "+5V"),
        Trace(26.5, 28.5, 26.5, 22.0, 0.50, "Top", "+5V"),
        Trace(26.5, 22.0, 27.2, 16.1, 0.50, "Top", "+5V"),
        # +5V Bottom spur to TP2 along y=33.2 rail (strictly below +12V)
        Trace(24.5, 33.2, 39.5, 33.2, 0.45, "Bottom", "+5V"),
        Trace(39.5, 33.2, 39.5, 35.0, 0.45, "Bottom", "+5V"),
        # +3V3 regulated rail on Top (0.40 mm): U7 OUT -> C5 -> U1 & R5/R6
        Trace(29.5, 21.9, 31.5, 25.5, 0.40, "Top", "+3V3"),
        Trace(31.5, 25.5, 35.8, 25.5, 0.40, "Top", "+3V3"),
        Trace(31.5, 25.5, 31.5, 32.0, 0.40, "Top", "+3V3"),
        # +3V3 Bottom rail along y=32.0 to TP3 + AS5600 bypass C7 (strictly below +5V)
        Trace(31.5, 32.0, 42.5, 32.0, 0.35, "Bottom", "+3V3"),
        Trace(42.5, 32.0, 42.5, 35.0, 0.35, "Bottom", "+3V3"),
        Trace(27.0, 21.5, 27.0, 25.0, 0.35, "Bottom", "+3V3"),
        Trace(27.0, 25.0, 31.5, 25.0, 0.35, "Bottom", "+3V3"),
        Trace(31.5, 25.0, 31.5, 32.0, 0.35, "Bottom", "+3V3"),
        # Half-duplex Bus Servo UART on Top (0.25 mm): U1 <-> U6 <-> J2
        Trace(35.8, 15.0, 25.3, 15.0, 0.25, "Top", "SERVO_DATA"),
        Trace(25.3, 15.0, 25.3, 11.0, 0.25, "Top", "SERVO_DATA"),
        Trace(22.7, 11.0, 20.5, 11.0, 0.25, "Top", "SERVO_DATA"),
        Trace(20.5, 11.0, 20.5, 4.2, 0.25, "Top", "SERVO_DATA"),
        # I2C bus on Top (0.20 mm): clean nested L-routes (outer SDA, inner SCL), zero crossing
        Trace(35.8, 12.0, 29.0, 12.0, 0.20, "Top", "I2C_SDA"),
        Trace(29.0, 12.0, 29.0, 5.6, 0.20, "Top", "I2C_SDA"),
        Trace(35.8, 9.5, 30.0, 9.5, 0.20, "Top", "I2C_SCL"),
        Trace(30.0, 9.5, 30.0, 5.6, 0.20, "Top", "I2C_SCL"),
        # I2C Bottom tap: U3 <-> U2 (strictly inside x=18..24.5, y=12.5..16.5)
        Trace(24.5, 16.5, 18.0, 16.5, 0.20, "Bottom", "I2C_SDA"),
        Trace(18.0, 16.5, 18.0, 12.5, 0.20, "Bottom", "I2C_SDA"),
        # GND return backbone on Bottom layer (0.60 mm), rises right of TP3 at x=45.5
        Trace(6.4, 19.0, 45.5, 19.0, 0.60, "Bottom", "GND"),
        Trace(45.5, 19.0, 45.5, 35.0, 0.50, "Bottom", "GND"),
        Trace(15.5, 4.2, 15.5, 19.0, 0.50, "Bottom", "GND"),
        Trace(27.0, 4.2, 27.0, 16.5, 0.45, "Bottom", "GND"),
    ]

    vias: list[Via] = [
        Via(15.5, 19.0, 0.60, 0.30, "GND"),
        Via(20.5, 19.0, 0.60, 0.30, "GND"),
        Via(33.8, 19.0, 0.60, 0.30, "GND"),
        Via(41.8, 19.0, 0.60, 0.30, "GND"),
        Via(24.5, 16.5, 0.60, 0.30, "I2C_SDA"),
        Via(27.0, 25.0, 0.60, 0.30, "+3V3"),
        Via(31.5, 32.0, 0.60, 0.30, "+3V3"),
        Via(17.5, 32.8, 0.60, 0.30, "+12V"),
        Via(24.5, 33.2, 0.60, 0.30, "+5V"),
        Via(36.5, 33.8, 0.60, 0.30, "+12V"),
        Via(39.5, 33.8, 0.60, 0.30, "+5V"),
        Via(42.5, 33.8, 0.60, 0.30, "+3V3"),
        Via(45.5, 33.8, 0.60, 0.30, "GND"),
    ]
    for v in vias:
        holes.append(Hole(v.x, v.y, v.drill_d, plated=True, label=f"VIA_{v.net}"))

    # Same-layer different-net trace short-circuit intersection check
    for i in range(len(traces)):
        t1 = traces[i]
        for j in range(i + 1, len(traces)):
            t2 = traces[j]
            if t1.layer == t2.layer and t1.net != t2.net:
                if _segments_intersect((t1.x1, t1.y1), (t1.x2, t1.y2), (t2.x1, t2.y1), (t2.x2, t2.y2)):
                    dfm_issues.append(
                        f"Trace crossing on {t1.layer}: {t1.net} ({t1.x1},{t1.y1})-({t1.x2},{t1.y2}) "
                        f"intersects {t2.net} ({t2.x1},{t2.y1})-({t2.x2},{t2.y2})"
                    )

    # Trace width & drill DFM assertions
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

    if dfm_issues:
        raise ValueError("Node-0 PCB DFM check failed: " + "; ".join(dfm_issues))

    # Render all 7 RS-274X Gerber layers + Excellon drill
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

    # Silkscreen component outlines, Pin-1 dots, and board legend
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
        silk.flash_circle(cx - cw / 2.0 + 0.6, cy + ch / 2.0 - 0.6, 0.40)  # Pin-1 marker

    f_silk.draw_text("RWC NODE-0 V0.1", 7.2, 36.2, height=1.05, stroke=0.16)
    f_silk.draw_text("12V", 35.1, 36.2, height=0.80, stroke=0.15)
    f_silk.draw_text("5V", 38.6, 36.2, height=0.80, stroke=0.15)
    f_silk.draw_text("3V3", 41.2, 36.2, height=0.80, stroke=0.15)
    f_silk.draw_text("GND", 44.3, 36.2, height=0.80, stroke=0.15)
    f_silk.draw_text("SERVO", 14.5, 0.8, height=0.85, stroke=0.15)
    f_silk.draw_text("I2C", 27.2, 0.8, height=0.85, stroke=0.15)
    b_silk.draw_text("MAGNET AXIS", 15.0, 14.0, height=0.95, stroke=0.15)
    # Crosshair on bottom silkscreen directly underneath Top-mounted AS5600 (20.5, 18.5)
    b_silk.draw_line(18.5, 18.5, 22.5, 18.5, 0.15)
    b_silk.draw_line(20.5, 16.5, 20.5, 20.5, 0.15)

    gerber_files: dict[str, str] = {
        "rwc_node0-F_Cu.gtl": f_cu.render(),
        "rwc_node0-B_Cu.gbl": b_cu.render(),
        "rwc_node0-F_Mask.gts": f_mask.render(),
        "rwc_node0-B_Mask.gbs": b_mask.render(),
        "rwc_node0-F_SilkS.gto": f_silk.render(),
        "rwc_node0-B_SilkS.gbo": b_silk.render(),
        "rwc_node0-Edge_Cuts.gm1": edge.render(),
    }
    for fname, content in gerber_files.items():
        _verify_gerber_syntax(fname, content)

    drill_text = render_excellon_drill(holes)
    if not drill_text.startswith("M48") or not drill_text.strip().endswith("M30"):
        raise ValueError("Excellon drill file failed syntax check")

    # Build deterministic gerbers_jlc.zip
    zip_buf = io.BytesIO()
    with zipfile.ZipFile(zip_buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        all_cam = {**gerber_files, "rwc_node0.drl": drill_text}
        for name in sorted(all_cam.keys()):
            zi = zipfile.ZipInfo(name, date_time=DETERMINISTIC_ZIP_DT)
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = 0o644 << 16
            zf.writestr(zi, all_cam[name].encode("utf-8"))
    gerber_zip_bytes = zip_buf.getvalue()

    # Build JLCPCB BOM & CPL CSVs
    bom_buf = io.StringIO()
    bw = csv.writer(bom_buf, lineterminator="\n")
    bw.writerow(["Comment", "Designator", "Footprint", "LCSC Part #"])
    for item in placements:
        bw.writerow([_csv_safe(item["comment"]), _csv_safe(item["designator"]), _csv_safe(item["footprint"]), _csv_safe(item["lcsc_part"]).upper()])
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
        side="Top", w=w, h=h, outline=outline, pads=pads, traces=traces, vias=vias, holes=holes, placements=placements
    ).encode("utf-8")
    svg_bot_bytes = _render_svg_preview(
        side="Bottom", w=w, h=h, outline=outline, pads=pads, traces=traces, vias=vias, holes=holes, placements=placements
    ).encode("utf-8")

    out_dir.mkdir(parents=True, exist_ok=True)
    written: dict[str, dict[str, Any]] = {}
    outputs = {
        "gerbers_jlc.zip": gerber_zip_bytes,
        "bom_jlc.csv": bom_bytes,
        "cpl_jlc.csv": cpl_bytes,
        "rwc_node0.kicad_pcb": kicad_bytes,
        "preview_top.svg": svg_top_bytes,
        "preview_bottom.svg": svg_bot_bytes,
    }
    for fname, raw in outputs.items():
        _atomic_write_bytes(out_dir / fname, raw)
        written[fname] = {"bytes": len(raw), "sha256": _sha256_bytes(raw)}

    assembly_sides = sorted({item["layer"] for item in placements})
    report = {
        "ok": True,
        "schema": "rwc.pcb_cam_pack.v1",
        "node_id": spec.get("node_id", "RWC-NODE-0"),
        "version": spec.get("version", "0.1.0"),
        "engineering_status": "BENCH_PROTOTYPE_ERC_REVIEW_REQUIRED",
        "board_mm": {"width": w, "height": h, "layers": 2, "thickness_mm": 1.6},
        "dfm": {
            "passed": True,
            "outline_closed": True,
            "courtyard_collisions": 0,
            "same_layer_trace_crossings": 0,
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
            "gerber_layers": sorted([*gerber_files.keys(), "rwc_node0.drl"]),
        },
        "artifacts": written,
    }
    _atomic_write_bytes(out_dir / "pcb_cam_report.json", (json.dumps(report, indent=2) + "\n").encode("utf-8"))
    return report


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Compile JLCPCB-ready RS-274X Gerber/Drill/BOM/CPL pack for RWC Node-0.")
    ap.add_argument("--out-dir", type=pathlib.Path, required=True, help="Output directory for CAM artifacts")
    ap.add_argument("--spec", type=pathlib.Path, default=None, help="Optional path to node0_spec.json")
    args = ap.parse_args(argv)
    report = compile_node0_pcb(args.out_dir, spec_path=args.spec)
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
