#!/usr/bin/env python3
"""Parametric industrial enclosure, DIN-rail clip, Mini-PCIe mock & 1:1 SVG compiler for RWC Node-1.

Reads `hardware/node-1/specs/pinmap_and_bom.json` directly as its single source of truth for:
  - PCB dimensions (`100.0 x 76.0 x 1.6 mm`) and vertical datum (`enclosure_pcb_standoff_z_mm = 5.0`)
  - 4x M3 PCB mounting holes (`(4.5,4.5)`, `(95.5,4.5)`, `(4.5,71.5)`, `(95.5,71.5)`)
  - ALL 17 North (field/front) & South (RF/debug/rear) edge connector panel cutout coordinates
  - Mini-PCIe Full-Size Organ Slot envelope (`50.95 x 30.0 mm`, `H = 8.0 mm` M2 standoffs)

Generates:
  - `stl/node1_chassis_base.stl`          (U-channel base shell, M3 standoffs, DIN bosses, louvers, 17 cutouts)
  - `stl/node1_top_cover.stl`             (inverted-U top cover, M3 countersunk tabs, louvers, laser nameplate recess)
  - `stl/node1_din_rail_clip.stl`         (35mm EN 60715 TS-35 DIN-rail clip with compliant spring-retention latch)
  - `stl/node1_minipcie_carrier_mock.stl` (PCI-SIG 50.95x30.0mm full-size Mini-PCIe mock + 8.0mm M2 standoffs)
  - `drawings/front_panel_cutouts.svg`    (1:1 North/Field panel cutout & white laser-etching manufacturing drawing)
  - `drawings/rear_panel_cutouts.svg`     (1:1 South/RF panel cutout & white laser-etching manufacturing drawing)
  - `cad_manifest.json`                   (RWAP-aligned mechanical manifest with SHA-256 hashes & tolerance stackup)
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys
from dataclasses import dataclass
from typing import Any
from xml.sax.saxutils import escape as xml_escape

sys.dont_write_bytecode = True

HERE = pathlib.Path(__file__).resolve().parent
DEFAULT_SPEC_PATH = HERE.parent / "specs" / "pinmap_and_bom.json"

if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import mesh_engine as me  # noqa: E402


@dataclass(frozen=True)
class EnclosureProfile:
    """Material / manufacturing profile parameters (all dimensions in mm)."""

    name: str
    wall_mm: float
    floor_mm: float
    top_mm: float
    pcb_side_gap_x_mm: float
    pcb_end_gap_y_mm: float
    interior_height_z_mm: float
    cover_slip_gap_x_mm: float
    cover_skirt_start_z_mm: float
    label_recess_depth_mm: float
    din_pitch_x_mm: float = 30.0


PROFILES: dict[str, EnclosureProfile] = {
    "prototype": EnclosureProfile(
        name="prototype_fdm_petg_asa",
        wall_mm=2.0,
        floor_mm=2.0,
        top_mm=2.0,
        pcb_side_gap_x_mm=1.0,
        pcb_end_gap_y_mm=0.5,
        interior_height_z_mm=28.0,
        cover_slip_gap_x_mm=0.2,
        cover_skirt_start_z_mm=12.0,
        label_recess_depth_mm=0.6,
    ),
    "sheetmetal": EnclosureProfile(
        name="sheetmetal_5052_h32_1p2mm",
        wall_mm=1.2,
        floor_mm=1.2,
        top_mm=1.2,
        pcb_side_gap_x_mm=1.8,
        pcb_end_gap_y_mm=1.3,
        interior_height_z_mm=28.0,
        cover_slip_gap_x_mm=0.2,
        cover_skirt_start_z_mm=12.0,
        label_recess_depth_mm=0.2,
    ),
}


@dataclass(frozen=True)
class CutoutWindow:
    """Resolved cutout window in chassis base coordinates (mm)."""

    designator: str
    name: str
    panel_label: str
    edge: str  # "north" or "south"
    layer: str
    shape: str  # "rect", "slot", "circle"
    populated_default: bool
    pcb_center_x: float
    pcb_center_z_from_bcu: float
    enc_center_x: float
    enc_center_z: float
    width: float
    height: float
    octagonal_stl: bool

    @property
    def x0(self) -> float:
        return round(self.enc_center_x - self.width / 2.0, 4)

    @property
    def x1(self) -> float:
        return round(self.enc_center_x + self.width / 2.0, 4)

    @property
    def z0(self) -> float:
        return round(self.enc_center_z - self.height / 2.0, 4)

    @property
    def z1(self) -> float:
        return round(self.enc_center_z + self.height / 2.0, 4)

    def to_dict(self) -> dict[str, Any]:
        return {
            "designator": self.designator,
            "name": self.name,
            "panel_label": self.panel_label,
            "edge": self.edge,
            "layer": self.layer,
            "shape": self.shape,
            "populated_default": self.populated_default,
            "pcb_center_x_mm": self.pcb_center_x,
            "pcb_center_z_from_bcu_mm": self.pcb_center_z_from_bcu,
            "enc_center_x_mm": self.enc_center_x,
            "enc_center_z_mm": self.enc_center_z,
            "width_mm": self.width,
            "height_mm": self.height,
            "enc_x_range_mm": [self.x0, self.x1],
            "enc_z_range_mm": [self.z0, self.z1],
        }


def load_spec(spec_path: pathlib.Path) -> dict[str, Any]:
    """Load and validate the single-source-of-truth hardware specification."""
    if not spec_path.is_file():
        raise FileNotFoundError(f"Hardware specification not found: {spec_path}")
    return json.loads(spec_path.read_text(encoding="utf-8"))


def compute_enclosure_datum(spec: dict[str, Any], prof: EnclosureProfile) -> dict[str, float]:
    """Derive exact enclosure outer envelope and PCB offset from spec + profile."""
    pcb = spec["pcb"]
    pcb_w = float(pcb["width_mm"])
    pcb_h = float(pcb["height_mm"])
    pcb_t = float(pcb["thickness_mm"])
    standoff_z = float(pcb["coordinate_system"]["enclosure_pcb_standoff_z_mm"])

    pcb_x0 = round(prof.wall_mm + prof.pcb_side_gap_x_mm, 4)
    pcb_y0 = round(prof.wall_mm + prof.pcb_end_gap_y_mm, 4)
    base_x = round(pcb_w + 2.0 * pcb_x0, 4)
    base_y = round(pcb_h + 2.0 * pcb_y0, 4)
    base_z = round(prof.floor_mm + prof.interior_height_z_mm, 4)
    z_pcb_bottom = round(prof.floor_mm + standoff_z, 4)
    z_pcb_top = round(z_pcb_bottom + pcb_t, 4)

    cover_inner_x = round(base_x + 2.0 * prof.cover_slip_gap_x_mm, 4)
    cover_outer_x = round(cover_inner_x + 2.0 * prof.wall_mm, 4)
    cover_outer_y = base_y
    cover_height_z = round((base_z + prof.top_mm) - prof.cover_skirt_start_z_mm, 4)
    assembled_z = round(base_z + prof.top_mm, 4)

    return {
        "pcb_w": pcb_w,
        "pcb_h": pcb_h,
        "pcb_t": pcb_t,
        "standoff_z": standoff_z,
        "pcb_x0": pcb_x0,
        "pcb_y0": pcb_y0,
        "base_x": base_x,
        "base_y": base_y,
        "base_z": base_z,
        "z_pcb_bottom": z_pcb_bottom,
        "z_pcb_top": z_pcb_top,
        "cover_inner_x": cover_inner_x,
        "cover_outer_x": cover_outer_x,
        "cover_outer_y": cover_outer_y,
        "cover_height_z": cover_height_z,
        "assembled_z": assembled_z,
    }


def extract_cutouts(spec: dict[str, Any], datum: dict[str, float]) -> list[CutoutWindow]:
    """Project all North/South edge connector cutouts from spec into enclosure coordinates."""
    out: list[CutoutWindow] = []
    for conn in spec["edge_connectors"]:
        edge = str(conn["edge"]).strip().lower()
        if edge not in ("north", "south"):
            raise ValueError(f"Unsupported connector edge {edge!r} on {conn.get('designator')}")
        pc = conn["panel_cutout_mm"]
        shape = str(pc["shape"]).strip().lower()
        pcb_cx = float(pc["center_x"])
        pcb_cz = float(pc["center_z_from_pcb_bottom"])
        if shape == "circle":
            w = float(pc["diameter"])
            h = float(pc["diameter"])
        else:
            w = float(pc["width"])
            h = float(pc["height"])

        enc_cx = round(datum["pcb_x0"] + pcb_cx, 4)
        enc_cz = round(datum["z_pcb_bottom"] + pcb_cz, 4)
        # Use stepped 8-sided cross-octagon in STL for circular apertures >= 3.0mm
        use_oct = shape == "circle" and w >= 3.0
        out.append(
            CutoutWindow(
                designator=str(conn["designator"]),
                name=str(conn["name"]),
                panel_label=str(conn.get("panel_label", conn["designator"])),
                edge=edge,
                layer=str(conn.get("layer", "Top")),
                shape=shape,
                populated_default=bool(conn.get("populated_default", True)),
                pcb_center_x=pcb_cx,
                pcb_center_z_from_bcu=pcb_cz,
                enc_center_x=enc_cx,
                enc_center_z=enc_cz,
                width=w,
                height=h,
                octagonal_stl=use_oct,
            )
        )
    return out


def _in_cutout_2d(x: float, z: float, cut: CutoutWindow) -> bool:
    """Test whether point (x, z) lies inside the cutout aperture in the STL grid."""
    if not (cut.x0 < x < cut.x1 and cut.z0 < z < cut.z1):
        return False
    if not cut.octagonal_stl:
        return True
    # Stepped cross-octagon inscribed in [x0, x1] x [z0, z1]: removes central + cardinal cells,
    # keeping the 4 diagonal corners solid (zero 2x2 checkerboard pinch edges!).
    flat_half = round(0.42 * (cut.width / 2.0), 4)
    in_x_band = abs(x - cut.enc_center_x) < flat_half
    in_z_band = abs(z - cut.enc_center_z) < flat_half
    return in_x_band or in_z_band


def _shared_side_features(datum: dict[str, float]) -> dict[str, Any]:
    """Define aligned side ventilation louvers & M3 cover mounting bosses shared by base & cover."""
    # Two horizontal louver bays along Y, 3 vertical slots per bay (6 per side = 12 total)
    louver_y_bays = [(20.0, 38.0), (43.0, 61.0)]
    louver_z_bands = [(15.0, 17.0), (19.5, 21.5), (24.0, 26.0)]
    # 2x M3 side cover tabs per side (4 total), safely clear of PCB & corner standoffs
    cover_screw_ys = [12.0, round(datum["base_y"] - 12.0, 4)]
    cover_screw_z = 22.0
    return {
        "louver_y_bays": louver_y_bays,
        "louver_z_bands": louver_z_bands,
        "cover_screw_ys": cover_screw_ys,
        "cover_screw_z": cover_screw_z,
    }


def build_chassis_base_mesh(
    spec: dict[str, Any],
    prof: EnclosureProfile,
    datum: dict[str, float],
    cutouts: list[CutoutWindow],
) -> tuple[list[me.Vec3], list[me.Tri], dict[str, Any]]:
    """Build watertight U-channel lower enclosure shell (`node1_chassis_base.stl`)."""
    bx, by, bz = datum["base_x"], datum["base_y"], datum["base_z"]
    w = prof.wall_mm
    fl = prof.floor_mm
    z_pcb_b = datum["z_pcb_bottom"]
    side = _shared_side_features(datum)

    # 4x M3 PCB mounting standoffs directly from spec
    standoff_half = 3.1  # 6.2mm outer square (< 6.5mm PCB keepout diameter)
    standoff_bore_half = 1.6  # 3.2mm M3 bore / brass insert pilot
    pcb_holes = [
        (
            str(h["id"]),
            round(datum["pcb_x0"] + float(h["x_mm"]), 4),
            round(datum["pcb_y0"] + float(h["y_mm"]), 4),
        )
        for h in spec["pcb"]["mounting_holes"]
    ]

    # 2x rear/bottom DIN-rail clip mounting bosses matching node1_din_rail_clip.stl
    din_cy = round(by / 2.0, 4)
    din_cx_l = round(bx / 2.0 - prof.din_pitch_x_mm / 2.0, 4)
    din_cx_r = round(bx / 2.0 + prof.din_pitch_x_mm / 2.0, 4)
    din_boss_half = 4.0  # 8.0 x 8.0 mm reinforced floor boss
    din_bore_half = 1.6  # 3.2 mm M3 through-bore
    din_boss_top_z = round(fl + 2.4, 4)  # 2.6mm electrical clearance below B.Cu at Z=7.0mm

    # 4x internal side cover M3 screw bosses on -X and +X walls
    sb_depth = 2.5
    sb_half = 3.5  # 7.0 x 7.0 mm boss pad
    sb_bore_half = 1.6  # 3.2 mm M3 hole
    sb_z = side["cover_screw_z"]

    xs: list[float] = [0.0, w, round(w + sb_depth, 4), round(bx - w - sb_depth, 4), round(bx - w, 4), bx]
    ys: list[float] = [0.0, w, round(by - w, 4), by]
    zs: list[float] = [0.0, fl, din_boss_top_z, z_pcb_b, bz]

    for _, hx, hy in pcb_holes:
        xs.extend([hx - standoff_half, hx - standoff_bore_half, hx + standoff_bore_half, hx + standoff_half])
        ys.extend([hy - standoff_half, hy - standoff_bore_half, hy + standoff_bore_half, hy + standoff_half])

    for dx in (din_cx_l, din_cx_r):
        xs.extend([dx - din_boss_half, dx - din_bore_half, dx + din_bore_half, dx + din_boss_half])
    ys.extend([din_cy - din_boss_half, din_cy - din_bore_half, din_cy + din_bore_half, din_cy + din_boss_half])

    for y0, y1 in side["louver_y_bays"]:
        ys.extend([y0, y1])
    for z0, z1 in side["louver_z_bands"]:
        zs.extend([z0, z1])

    for sy in side["cover_screw_ys"]:
        ys.extend([sy - sb_half, sy - sb_bore_half, sy + sb_bore_half, sy + sb_half])
    zs.extend([sb_z - sb_half, sb_z - sb_bore_half, sb_z + sb_bore_half, sb_z + sb_half])

    north_cuts = [c for c in cutouts if c.edge == "north"]
    south_cuts = [c for c in cutouts if c.edge == "south"]

    for cut in cutouts:
        xs.extend([cut.x0, cut.x1])
        zs.extend([cut.z0, cut.z1])
        if cut.octagonal_stl:
            fh = round(0.42 * (cut.width / 2.0), 4)
            xs.extend([round(cut.enc_center_x - fh, 4), round(cut.enc_center_x + fh, 4)])
            zs.extend([round(cut.enc_center_z - fh, 4), round(cut.enc_center_z + fh, 4)])

    def is_solid(x: float, y: float, z: float) -> bool:
        # 1) Bottom floor plate (Z in [0, fl]) with twin DIN-rail M3 through-bores
        if z < fl:
            for dx in (din_cx_l, din_cx_r):
                if abs(x - dx) < din_bore_half and abs(y - din_cy) < din_bore_half:
                    return False
            return True

        # 2) South / Rear RF & Debug panel wall (Y in [0, w])
        if y < w:
            for cut in south_cuts:
                if _in_cutout_2d(x, z, cut):
                    return False
            return True

        # 3) North / Front Industrial Field panel wall (Y in [by - w, by])
        if y > by - w:
            for cut in north_cuts:
                if _in_cutout_2d(x, z, cut):
                    return False
            return True

        # 4) West (-X) and East (+X) side walls with ventilation louvers & side M3 holes
        on_side_wall = x < w or x > bx - w
        if on_side_wall:
            for sy in side["cover_screw_ys"]:
                if abs(y - sy) < sb_bore_half and abs(z - sb_z) < sb_bore_half:
                    return False
            in_ly = any(y0 < y < y1 for y0, y1 in side["louver_y_bays"])
            in_lz = any(z0 < z < z1 for z0, z1 in side["louver_z_bands"])
            if in_ly and in_lz:
                return False
            return True

        # 5) Internal side cover M3 screw bosses protruding inward from -X and +X walls
        near_side_boss_x = (w < x < w + sb_depth) or (bx - w - sb_depth < x < bx - w)
        if near_side_boss_x and abs(z - sb_z) < sb_half:
            for sy in side["cover_screw_ys"]:
                if abs(y - sy) < sb_half:
                    if abs(y - sy) < sb_bore_half and abs(z - sb_z) < sb_bore_half:
                        return False
                    return True

        # 6) 4x Internal M3 PCB mounting standoffs (Z in [fl, z_pcb_bottom])
        if fl < z < z_pcb_b:
            for _, hx, hy in pcb_holes:
                if abs(x - hx) < standoff_half and abs(y - hy) < standoff_half:
                    if abs(x - hx) < standoff_bore_half and abs(y - hy) < standoff_bore_half:
                        return False
                    return True

        # 7) 2x Internal DIN-rail mounting bosses on floor (Z in [fl, din_boss_top_z])
        if fl < z < din_boss_top_z:
            for dx in (din_cx_l, din_cx_r):
                if abs(x - dx) < din_boss_half and abs(y - din_cy) < din_boss_half:
                    if abs(x - dx) < din_bore_half and abs(y - din_cy) < din_bore_half:
                        return False
                    return True

        return False

    verts, tris = me.build_rectilinear_solid(xs, ys, zs, is_solid)
    meta = {
        "envelope_mm": [bx, by, bz],
        "wall_mm": w,
        "floor_mm": fl,
        "pcb_origin_enc_mm": [datum["pcb_x0"], datum["pcb_y0"], z_pcb_b],
        "pcb_standoffs_m3_enc_xy_mm": [{"id": hid, "x_mm": hx, "y_mm": hy} for hid, hx, hy in pcb_holes],
        "din_bosses_m3_enc_xy_mm": [[din_cx_l, din_cy], [din_cx_r, din_cy]],
        "side_cover_m3_bosses_yz_mm": [[sy, sb_z] for sy in side["cover_screw_ys"]],
        "louver_slot_count_total": 2 * len(side["louver_y_bays"]) * len(side["louver_z_bands"]),
        "north_cutout_count": len(north_cuts),
        "south_cutout_count": len(south_cuts),
    }
    return verts, tris, meta


def build_top_cover_mesh(
    prof: EnclosureProfile,
    datum: dict[str, float],
) -> tuple[list[me.Vec3], list[me.Tri], dict[str, Any]]:
    """Build watertight inverted-U top cover (`node1_top_cover.stl`) with M3 tabs & label recess.

    Local frame rests upright on Z=0 (skirt bottom edge = assembly Z=cover_skirt_start_z_mm).
    Assembly transform: translate by (-wall - cover_slip_gap_x, 0.0, cover_skirt_start_z_mm)
    relative to chassis base origin.
    """
    cx = datum["cover_outer_x"]
    cy = datum["cover_outer_y"]
    cz = datum["cover_height_z"]
    w = prof.wall_mm
    t_top = prof.top_mm
    z0_asm = prof.cover_skirt_start_z_mm
    side = _shared_side_features(datum)

    # Top laser-etching nameplate recess centered on outer roof
    recess_w = 78.0
    recess_l = 48.0
    rx0 = round((cx - recess_w) / 2.0, 4)
    rx1 = round((cx + recess_w) / 2.0, 4)
    ry0 = round((cy - recess_l) / 2.0, 4)
    ry1 = round((cy + recess_l) / 2.0, 4)
    rz_floor = round(cz - prof.label_recess_depth_mm, 4)

    # Side countersunk M3 holes matching chassis base bosses
    sc_z_local = round(side["cover_screw_z"] - z0_asm, 4)
    sc_bore_half = 1.7  # 3.4mm M3 clearance
    sc_csink_half = 3.1  # 6.2mm countersunk screw head pocket
    csink_depth = round(min(0.8, w * 0.45), 4)

    xs: list[float] = [
        0.0,
        csink_depth,
        w,
        rx0,
        rx1,
        round(cx - w, 4),
        round(cx - csink_depth, 4),
        cx,
    ]
    ys: list[float] = [0.0, ry0, ry1, cy]
    zs: list[float] = [0.0, round(cz - t_top, 4), rz_floor, cz]

    louver_z_local = [(round(a - z0_asm, 4), round(b - z0_asm, 4)) for a, b in side["louver_z_bands"]]
    for y0, y1 in side["louver_y_bays"]:
        ys.extend([y0, y1])
    for za, zb in louver_z_local:
        zs.extend([za, zb])

    for sy in side["cover_screw_ys"]:
        ys.extend([sy - sc_csink_half, sy - sc_bore_half, sy + sc_bore_half, sy + sc_csink_half])
    zs.extend(
        [
            round(sc_z_local - sc_csink_half, 4),
            round(sc_z_local - sc_bore_half, 4),
            round(sc_z_local + sc_bore_half, 4),
            round(sc_z_local + sc_csink_half, 4),
        ]
    )

    def is_solid(x: float, y: float, z: float) -> bool:
        # 1) Top roof plate with laser-etching nameplate recess
        if z > cz - t_top:
            if z > rz_floor and rx0 < x < rx1 and ry0 < y < ry1:
                return False
            return True

        # 2) Side skirts along -X and +X with aligned louvers & countersunk M3 screw tabs
        on_left = x < w
        on_right = x > cx - w
        if on_left or on_right:
            for sy in side["cover_screw_ys"]:
                if abs(y - sy) < sc_bore_half and abs(z - sc_z_local) < sc_bore_half:
                    return False
                in_outer_csink = (on_left and x < csink_depth) or (on_right and x > cx - csink_depth)
                if in_outer_csink and abs(y - sy) < sc_csink_half and abs(z - sc_z_local) < sc_csink_half:
                    return False
            in_ly = any(y0 < y < y1 for y0, y1 in side["louver_y_bays"])
            in_lz = any(za < z < zb for za, zb in louver_z_local)
            if in_ly and in_lz:
                return False
            return True

        return False

    verts, tris = me.build_rectilinear_solid(xs, ys, zs, is_solid)
    meta = {
        "envelope_mm": [cx, cy, cz],
        "inner_span_x_mm": datum["cover_inner_x"],
        "slip_clearance_per_side_mm": prof.cover_slip_gap_x_mm,
        "assembly_offset_from_base_mm": [
            round(-(w + prof.cover_slip_gap_x_mm), 4),
            0.0,
            z0_asm,
        ],
        "label_recess_mm": {
            "width_x": recess_w,
            "length_y": recess_l,
            "depth_z": prof.label_recess_depth_mm,
        },
        "side_m3_countersunk_holes_local_yz_mm": [[sy, sc_z_local] for sy in side["cover_screw_ys"]],
        "louver_slot_count_total": 2 * len(side["louver_y_bays"]) * len(louver_z_local),
    }
    return verts, tris, meta


def _render_panel_svg(
    *,
    edge: str,
    drawing_no: str,
    title: str,
    subtitle: str,
    datum: dict[str, float],
    cutouts: list[CutoutWindow],
    spec: dict[str, Any],
) -> str:
    """Render a 1:1 physical-millimeter CNC laser-cut & white laser-etching SVG drawing.

    1 SVG user unit == 1.000 mm.
    View direction:
      - South/Rear panel (`edge == "south"`): external elevation looking +Y; left = West (X_enc=0)
      - North/Front panel (`edge == "north"`): external elevation looking -Y; left = East (X_enc=base_x)
    """
    bx = datum["base_x"]
    bz = datum["base_z"]
    z_pcb_b = datum["z_pcb_bottom"]
    z_pcb_t = datum["z_pcb_top"]

    # Drawing sheet layout in mm (1:1 scale)
    sheet_w = 176.0
    sheet_h = 122.0
    px0 = 35.0  # Panel left edge in SVG mm
    py0 = 24.0  # Panel top edge (Z = bz) in SVG mm

    def panel_x_from_enc(enc_x: float) -> float:
        if edge == "north":
            return round(bx - enc_x, 4)
        return round(enc_x, 4)

    def svg_x(panel_x: float) -> float:
        return round(px0 + panel_x, 4)

    def svg_y(enc_z: float) -> float:
        return round(py0 + (bz - enc_z), 4)

    edge_cuts = sorted(
        [c for c in cutouts if c.edge == edge],
        key=lambda c: panel_x_from_enc(c.enc_center_x),
    )

    lines: list[str] = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        (
            f'<svg xmlns="http://www.w3.org/2000/svg" '
            f'width="{sheet_w:.1f}mm" height="{sheet_h:.1f}mm" '
            f'viewBox="0 0 {sheet_w:.1f} {sheet_h:.1f}" '
            f'data-scale="1:1" data-units="mm" data-edge="{edge}" '
            f'data-panel-width-mm="{bx:.2f}" data-panel-height-mm="{bz:.2f}">'
        ),
        "  <defs>",
        '    <style type="text/css"><![CDATA[',
        "      .sheet-bg { fill: #f7f8fa; stroke: #1e293b; stroke-width: 0.35; }",
        "      .panel-body { fill: #1c222b; stroke: #0f172a; stroke-width: 0.30; }",
        "      .cut-outline { fill: #f7f8fa; stroke: #e11d48; stroke-width: 0.18; }",
        "      .cut-knockout { fill: #334155; stroke: #f59e0b; stroke-width: 0.18; stroke-dasharray: 1.0 0.6; }",
        "      .datum-line { stroke: #38bdf8; stroke-width: 0.14; stroke-dasharray: 1.4 0.8; }",
        "      .dim-line { stroke: #334155; stroke-width: 0.16; }",
        "      .silk-lg { fill: #ffffff; font-family: 'Helvetica Neue', Arial, sans-serif; font-size: 2.2px; font-weight: 700; text-anchor: middle; }",
        "      .silk-sm { fill: #e2e8f0; font-family: 'Helvetica Neue', Arial, sans-serif; font-size: 1.55px; font-weight: 600; text-anchor: middle; }",
        "      .silk-tiny { fill: #cbd5e1; font-family: 'Helvetica Neue', Arial, sans-serif; font-size: 1.25px; text-anchor: middle; }",
        "      .dim-txt { fill: #0f172a; font-family: 'Helvetica Neue', Arial, sans-serif; font-size: 2.2px; text-anchor: middle; }",
        "      .tbl-hdr { fill: #0f172a; font-family: 'Courier New', monospace; font-size: 1.85px; font-weight: 700; }",
        "      .tbl-row { fill: #1e293b; font-family: 'Courier New', monospace; font-size: 1.75px; }",
        "      .title-lg { fill: #0f172a; font-family: 'Helvetica Neue', Arial, sans-serif; font-size: 3.4px; font-weight: 700; }",
        "      .title-sm { fill: #475569; font-family: 'Helvetica Neue', Arial, sans-serif; font-size: 2.0px; }",
        "    ]]></style>",
        "  </defs>",
        "",
        f'  <rect x="2.0" y="2.0" width="{sheet_w - 4.0:.1f}" height="{sheet_h - 4.0:.1f}" class="sheet-bg" />',
        f'  <text x="6.0" y="8.2" class="title-lg">{xml_escape(title)}</text>',
        f'  <text x="6.0" y="11.8" class="title-sm">{xml_escape(subtitle)}</text>',
        f'  <text x="{sheet_w - 6.0:.1f}" y="8.2" class="title-sm" text-anchor="end">DWG: {xml_escape(drawing_no)} | SCALE 1:1 (MM) | ISO 2768-mK (+/-0.10mm)</text>',
        f'  <text x="{sheet_w - 6.0:.1f}" y="11.8" class="title-sm" text-anchor="end">MATERIAL: 1.2mm 5052-H32 Al / SPCC Matte Black + White Laser Etch (Rev-A FDM 2.0mm Ref)</text>',
        "",
        "  <!-- 1:1 Panel Body & PCB Z-Datum References -->",
        f'  <g id="panel_outline" data-width-mm="{bx:.2f}" data-height-mm="{bz:.2f}">',
        f'    <rect x="{px0:.4f}" y="{py0:.4f}" width="{bx:.4f}" height="{bz:.4f}" class="panel-body" />',
        f'    <line x1="{px0 - 2.0:.4f}" y1="{svg_y(z_pcb_b):.4f}" x2="{px0 + bx + 2.0:.4f}" y2="{svg_y(z_pcb_b):.4f}" class="datum-line" />',
        f'    <line x1="{px0 - 2.0:.4f}" y1="{svg_y(z_pcb_t):.4f}" x2="{px0 + bx + 2.0:.4f}" y2="{svg_y(z_pcb_t):.4f}" class="datum-line" />',
        f'    <text x="{px0 + bx + 3.0:.2f}" y="{svg_y(z_pcb_b) + 0.6:.2f}" class="tbl-row">PCB B.Cu Z={z_pcb_b:.1f}</text>',
        f'    <text x="{px0 + bx + 3.0:.2f}" y="{svg_y(z_pcb_t) - 0.5:.2f}" class="tbl-row">PCB F.Cu Z={z_pcb_t:.1f}</text>',
        "  </g>",
        "",
        "  <!-- Overall Panel Dimensions (1:1 mm) -->",
        '  <g id="overall_dimensions">',
        f'    <line x1="{px0:.4f}" y1="{py0 - 5.0:.4f}" x2="{px0 + bx:.4f}" y2="{py0 - 5.0:.4f}" class="dim-line" />',
        f'    <line x1="{px0:.4f}" y1="{py0 - 6.5:.4f}" x2="{px0:.4f}" y2="{py0 - 0.5:.4f}" class="dim-line" />',
        f'    <line x1="{px0 + bx:.4f}" y1="{py0 - 6.5:.4f}" x2="{px0 + bx:.4f}" y2="{py0 - 0.5:.4f}" class="dim-line" />',
        f'    <text x="{px0 + bx / 2.0:.2f}" y="{py0 - 6.2:.2f}" class="dim-txt">{bx:.2f} mm (PCB {datum["pcb_w"]:.1f} mm centered)</text>',
        f'    <line x1="{px0 - 6.0:.4f}" y1="{py0:.4f}" x2="{px0 - 6.0:.4f}" y2="{py0 + bz:.4f}" class="dim-line" />',
        f'    <line x1="{px0 - 7.5:.4f}" y1="{py0:.4f}" x2="{px0 - 0.5:.4f}" y2="{py0:.4f}" class="dim-line" />',
        f'    <line x1="{px0 - 7.5:.4f}" y1="{py0 + bz:.4f}" x2="{px0 - 0.5:.4f}" y2="{py0 + bz:.4f}" class="dim-line" />',
        f'    <text x="{px0 - 9.0:.2f}" y="{py0 + bz / 2.0:.2f}" class="dim-txt" transform="rotate(-90 {px0 - 9.0:.2f} {py0 + bz / 2.0:.2f})">{bz:.2f} mm</text>',
        "  </g>",
        "",
        "  <!-- 1:1 Cutout Contours (Fiber Laser / CNC Punch Layer) -->",
        '  <g id="laser_cutouts">',
    ]

    for cut in edge_cuts:
        pcx = panel_x_from_enc(cut.enc_center_x)
        sx_c = svg_x(pcx)
        sy_c = svg_y(cut.enc_center_z)
        cls = "cut-outline" if cut.populated_default else "cut-knockout"
        attrs = (
            f'data-designator="{xml_escape(cut.designator)}" '
            f'data-shape="{xml_escape(cut.shape)}" '
            f'data-pcb-x="{cut.pcb_center_x:.3f}" '
            f'data-enc-x="{cut.enc_center_x:.3f}" '
            f'data-panel-x="{pcx:.3f}" '
            f'data-enc-z="{cut.enc_center_z:.3f}" '
            f'data-z-from-bcu="{cut.pcb_center_z_from_bcu:.3f}" '
            f'data-width="{cut.width:.3f}" '
            f'data-height="{cut.height:.3f}"'
        )
        if cut.shape == "circle":
            r = round(cut.width / 2.0, 4)
            lines.append(f'    <circle cx="{sx_c:.4f}" cy="{sy_c:.4f}" r="{r:.4f}" class="{cls}" {attrs} />')
        elif cut.shape == "slot":
            rx = round(min(cut.width, cut.height) / 2.0, 4)
            x_left = round(sx_c - cut.width / 2.0, 4)
            y_top = round(sy_c - cut.height / 2.0, 4)
            lines.append(
                f'    <rect x="{x_left:.4f}" y="{y_top:.4f}" width="{cut.width:.4f}" '
                f'height="{cut.height:.4f}" rx="{rx:.4f}" ry="{rx:.4f}" class="{cls}" {attrs} />'
            )
        else:
            x_left = round(sx_c - cut.width / 2.0, 4)
            y_top = round(sy_c - cut.height / 2.0, 4)
            lines.append(
                f'    <rect x="{x_left:.4f}" y="{y_top:.4f}" width="{cut.width:.4f}" '
                f'height="{cut.height:.4f}" class="{cls}" {attrs} />'
            )

    lines.append("  </g>")
    lines.append("")
    lines.append("  <!-- White Laser-Etching Silkscreen Layer -->")
    lines.append('  <g id="laser_silkscreen">')

    # Clean, non-overlapping white laser-marking legend above/below cutouts
    short_labels: dict[str, tuple[str, str]] = {
        "J_PWR": ("DC 9-36V", "+  -  PE"),
        "J_IO": ("DI/AI/DO", "DI1-2 DO1-2 AI1-2"),
        "J_BUS": ("RS485 / 232 / CAN", "485-1 485-2 232 CAN"),
        "J_ETH": ("ETH", "10/100M"),
        "J_USBA": ("USB-A", "5V 0.5A"),
        "J_SIM": ("NANO SIM", ""),
        "J_TF": ("TF CARD", ""),
        "J_SMA1": ("4G", "LTE"),
        "J_USBC": ("USB-C", "CONSOLE"),
        "SW_RELOAD": ("RELOAD", ""),
        "LED_PWR": ("PWR", ""),
        "LED_1": ("L1", ""),
        "LED_2": ("L2", ""),
        "LED_3": ("L3", ""),
        "J_SMA2": ("GNSS", "EXT"),
        "J_SMA3": ("AUX", "KNOCKOUT"),
        "J_SMA4": ("WiFi/BT", "2.4G"),
    }

    for cut in edge_cuts:
        pcx = panel_x_from_enc(cut.enc_center_x)
        sx_c = svg_x(pcx)
        main_lbl, sub_lbl = short_labels.get(cut.designator, (cut.panel_label, ""))
        if cut.designator in ("J_SIM", "J_TF"):
            # Bottom-slot label etched below the card slot near floor web
            ly = round(svg_y(cut.z0) + 2.1, 4)
            lines.append(f'    <text x="{sx_c:.4f}" y="{ly:.4f}" class="silk-sm">{xml_escape(main_lbl)}</text>')
        elif cut.designator.startswith("LED_"):
            # Compact vertical stagger for 3.0mm pitch LED array
            ly = round(svg_y(cut.z1) - 1.4, 4)
            lines.append(f'    <text x="{sx_c:.4f}" y="{ly:.4f}" class="silk-tiny">{xml_escape(main_lbl)}</text>')
        else:
            ly = round(svg_y(cut.z1) - 2.3, 4)
            if ly < py0 + 2.2:
                ly = round(py0 + 2.6, 4)
            lines.append(f'    <text x="{sx_c:.4f}" y="{ly:.4f}" class="silk-lg">{xml_escape(main_lbl)}</text>')
            if sub_lbl:
                ly2 = round(ly + 1.8, 4)
                if ly2 < svg_y(cut.z1) - 0.35:
                    lines.append(
                        f'    <text x="{sx_c:.4f}" y="{ly2:.4f}" class="silk-tiny">{xml_escape(sub_lbl)}</text>'
                    )

    if edge == "south":
        lines.append(
            f'    <text x="{px0 + bx / 2.0:.2f}" y="{py0 + 4.0:.2f}" class="silk-lg">'
            f'RWC INDUSTRIAL NODE-1  |  RF &amp; DEBUG PANEL</text>'
        )
    else:
        lines.append(
            f'    <text x="{px0 + 13.0:.2f}" y="{py0 + bz - 1.8:.2f}" class="silk-tiny">'
            f'RWC-NODE-1 REV-A</text>'
        )

    lines.append("  </g>")
    lines.append("")

    # Coordinate Inspection Schedule Table below panel
    tbl_y = py0 + bz + 10.0
    lines.append('  <g id="cutout_schedule">')
    lines.append(
        f'    <text x="6.0" y="{tbl_y:.2f}" class="tbl-hdr">'
        f'DESIGNATOR   LABEL                SHAPE   PANEL_X(mm)  PCB_X(mm)  ENC_Z(mm)  Z_BCU(mm)  SIZE(W x H mm)  NOTE</text>'
    )
    lines.append(
        f'    <line x1="6.0" y1="{tbl_y + 1.0:.2f}" x2="{sheet_w - 6.0:.1f}" y2="{tbl_y + 1.0:.2f}" class="dim-line" />'
    )
    row_y = tbl_y + 3.6
    for cut in edge_cuts:
        pcx = panel_x_from_enc(cut.enc_center_x)
        size_s = f"D={cut.width:.2f}" if cut.shape == "circle" else f"{cut.width:.2f}x{cut.height:.2f}"
        note = "DNP knockout" if not cut.populated_default else f"{cut.layer}"
        row_txt = (
            f"{cut.designator:<12s} {cut.panel_label[:19]:<20s} {cut.shape:<7s} "
            f"{pcx:>10.2f}  {cut.pcb_center_x:>9.2f}  {cut.enc_center_z:>9.2f}  "
            f"{cut.pcb_center_z_from_bcu:>9.2f}  {size_s:<15s} {note}"
        )
        lines.append(f'    <text x="6.0" y="{row_y:.2f}" class="tbl-row" xml:space="preserve">{xml_escape(row_txt)}</text>')
        row_y += 2.85

    lines.append("  </g>")

    # Reference scale bar (20.0 mm exact) in lower-right corner
    sb_x = sheet_w - 30.0
    sb_y = sheet_h - 8.0
    lines.extend(
        [
            '  <g id="scale_bar">',
            f'    <line x1="{sb_x:.2f}" y1="{sb_y:.2f}" x2="{sb_x + 20.0:.2f}" y2="{sb_y:.2f}" class="dim-line" />',
            f'    <line x1="{sb_x:.2f}" y1="{sb_y - 1.5:.2f}" x2="{sb_x:.2f}" y2="{sb_y + 1.5:.2f}" class="dim-line" />',
            f'    <line x1="{sb_x + 20.0:.2f}" y1="{sb_y - 1.5:.2f}" x2="{sb_x + 20.0:.2f}" y2="{sb_y + 1.5:.2f}" class="dim-line" />',
            f'    <text x="{sb_x + 10.0:.2f}" y="{sb_y - 2.0:.2f}" class="dim-txt">20.00 mm (1:1 VERIFY)</text>',
            "  </g>",
            "</svg>",
            "",
        ]
    )
    return "\n".join(lines)


def _extract_minipcie_params(spec: dict[str, Any]) -> tuple[float, float, float, float]:
    """Read Mini-PCIe card envelope & M2 standoff height from spec functional_zones."""
    for zone in spec["pcb"].get("functional_zones", []):
        if zone.get("zone_id") == "Z6_MINIPCIE_ORGAN_SLOT":
            card_l, card_w, card_total_h = (float(v) for v in zone["card_envelope_mm"])
            standoff_h = float(zone["m2_standoffs_mm"][0]["height_mm"])
            pcb_t = 1.0
            shield_h = round(max(card_total_h - pcb_t, 1.0), 4)
            return card_l, card_w, standoff_h, shield_h
    return 50.95, 30.0, 8.0, 3.5


def compile_node1_cad(
    *,
    spec_path: pathlib.Path = DEFAULT_SPEC_PATH,
    out_root: pathlib.Path = HERE,
    profile_name: str = "prototype",
) -> dict[str, Any]:
    """Compile all 4 watertight STLs, 2x 1:1 SVGs, and `cad_manifest.json` from spec."""
    if profile_name not in PROFILES:
        raise ValueError(f"Unknown profile {profile_name!r}; choose from {sorted(PROFILES)}")
    prof = PROFILES[profile_name]
    spec = load_spec(spec_path)
    datum = compute_enclosure_datum(spec, prof)
    cutouts = extract_cutouts(spec, datum)

    stl_dir = out_root / "stl"
    draw_dir = out_root / "drawings"
    stl_dir.mkdir(parents=True, exist_ok=True)
    draw_dir.mkdir(parents=True, exist_ok=True)

    # 1) Chassis Base STL
    base_v, base_t, base_meta = build_chassis_base_mesh(spec, prof, datum, cutouts)
    base_chk = me.verify_manifold_mesh(base_v, base_t)
    if not base_chk["watertight"]:
        raise RuntimeError(f"node1_chassis_base failed watertight check: {base_chk}")
    base_stl_path = stl_dir / "node1_chassis_base.stl"
    base_bytes, base_sha = me.write_binary_stl(
        base_stl_path, base_v, base_t, "RWC Industrial Node-1 Rev-A Chassis Base"
    )

    # 2) Top Cover STL
    cov_v, cov_t, cov_meta = build_top_cover_mesh(prof, datum)
    cov_chk = me.verify_manifold_mesh(cov_v, cov_t)
    if not cov_chk["watertight"]:
        raise RuntimeError(f"node1_top_cover failed watertight check: {cov_chk}")
    cov_stl_path = stl_dir / "node1_top_cover.stl"
    cov_bytes, cov_sha = me.write_binary_stl(
        cov_stl_path, cov_v, cov_t, "RWC Industrial Node-1 Rev-A Top Cover"
    )

    # 3) EN 60715 35mm DIN-Rail Clip STL
    din_v, din_t, din_meta = me.build_din_rail_clip_mesh(mount_hole_pitch_x_mm=prof.din_pitch_x_mm)
    din_chk = me.verify_manifold_mesh(din_v, din_t)
    if not din_chk["watertight"]:
        raise RuntimeError(f"node1_din_rail_clip failed watertight check: {din_chk}")
    din_stl_path = stl_dir / "node1_din_rail_clip.stl"
    din_bytes, din_sha = me.write_binary_stl(
        din_stl_path, din_v, din_t, "RWC Industrial Node-1 EN 60715 TS-35 DIN-Rail Clip"
    )

    # 4) Mini-PCIe Full-Size Carrier Mock STL (50.95 x 30.0 mm + 8.0mm M2 standoffs)
    mp_l, mp_w, mp_st_h, mp_sh_h = _extract_minipcie_params(spec)
    mp_v, mp_t, mp_meta = me.build_minipcie_carrier_mock_mesh(
        length_x_mm=mp_l,
        width_y_mm=mp_w,
        standoff_h_mm=mp_st_h,
        pcb_thick_mm=1.0,
        shield_h_mm=mp_sh_h,
    )
    mp_chk = me.verify_manifold_mesh(mp_v, mp_t)
    if not mp_chk["watertight"]:
        raise RuntimeError(f"node1_minipcie_carrier_mock failed watertight check: {mp_chk}")
    mp_stl_path = stl_dir / "node1_minipcie_carrier_mock.stl"
    mp_bytes, mp_sha = me.write_binary_stl(
        mp_stl_path, mp_v, mp_t, "RWC Industrial Node-1 Mini-PCIe Full-Size Mock 50.95x30mm"
    )

    # 5) 1:1 Front (North/Field) & Rear (South/RF) Panel Cutout SVGs
    front_svg = _render_panel_svg(
        edge="north",
        drawing_no="RWC-NODE1-MECH-FP01",
        title="RWC INDUSTRIAL NODE-1 — FRONT (NORTH / FIELD) PANEL CUTOUTS & LASER MARKING",
        subtitle="Exterior Elevation Looking -Y (North PCB Edge y=76.0mm) | DC 9-36V, DI/AI/DO, RS485-1/2, RS232, CAN-FD, ETH, USB-A, Nano SIM, TF Card",
        datum=datum,
        cutouts=cutouts,
        spec=spec,
    )
    rear_svg = _render_panel_svg(
        edge="south",
        drawing_no="RWC-NODE1-MECH-RP01",
        title="RWC INDUSTRIAL NODE-1 — REAR (SOUTH / RF & DEBUG) PANEL CUTOUTS & LASER MARKING",
        subtitle="Exterior Elevation Looking +Y (South PCB Edge y=0.0mm) | 4G SMA, USB-C, Reload, PWR/LED1-3, GNSS SMA, AUX Knockout, WiFi/BT SMA",
        datum=datum,
        cutouts=cutouts,
        spec=spec,
    )
    front_svg_path = draw_dir / "front_panel_cutouts.svg"
    rear_svg_path = draw_dir / "rear_panel_cutouts.svg"
    me.atomic_write_text(front_svg_path, front_svg)
    me.atomic_write_text(rear_svg_path, rear_svg)

    manifest: dict[str, Any] = {
        "schema": "rwap.catalog.v1",
        "node_id": spec["node_id"],
        "revision": spec["revision"],
        "verification_state": "DESIGN_CAD",
        "profile": prof.name,
        "source_spec": "../specs/pinmap_and_bom.json",
        "datum_mm": datum,
        "assembled_envelope_mm": [
            datum["cover_outer_x"],
            datum["cover_outer_y"],
            datum["assembled_z"],
        ],
        "assembled_with_din_clip_z_mm": round(datum["assembled_z"] + 12.0, 4),
        "vertical_stackup_mm": {
            "chassis_outer_floor_z": 0.0,
            "chassis_interior_floor_z": prof.floor_mm,
            "din_boss_top_z": round(prof.floor_mm + 2.4, 4),
            "pcb_bottom_bcu_z": datum["z_pcb_bottom"],
            "pcb_top_fcu_z": datum["z_pcb_top"],
            "minipcie_card_top_z": round(datum["z_pcb_top"] + mp_st_h + 1.0 + mp_sh_h, 4),
            "chassis_interior_ceiling_z": datum["base_z"],
            "top_cover_outer_roof_z": datum["assembled_z"],
            "headroom_above_minipcie_mm": round(
                datum["base_z"] - (datum["z_pcb_top"] + mp_st_h + 1.0 + mp_sh_h), 4
            ),
        },
        "cutouts": [c.to_dict() for c in cutouts],
        "artifacts": [
            {
                "filename": "stl/node1_chassis_base.stl",
                "truth_layer": "stl_3d_cad",
                "bytes": len(base_bytes),
                "sha256": base_sha,
                "mesh": base_chk,
                "features": base_meta,
            },
            {
                "filename": "stl/node1_top_cover.stl",
                "truth_layer": "stl_3d_cad",
                "bytes": len(cov_bytes),
                "sha256": cov_sha,
                "mesh": cov_chk,
                "features": cov_meta,
            },
            {
                "filename": "stl/node1_din_rail_clip.stl",
                "truth_layer": "stl_3d_cad",
                "bytes": len(din_bytes),
                "sha256": din_sha,
                "mesh": din_chk,
                "features": din_meta,
            },
            {
                "filename": "stl/node1_minipcie_carrier_mock.stl",
                "truth_layer": "stl_3d_cad",
                "bytes": len(mp_bytes),
                "sha256": mp_sha,
                "mesh": mp_chk,
                "features": mp_meta,
            },
        ],
        "drawings": [
            {"filename": "drawings/front_panel_cutouts.svg", "edge": "north", "scale": "1:1"},
            {"filename": "drawings/rear_panel_cutouts.svg", "edge": "south", "scale": "1:1"},
            {"filename": "drawings/MECHANICAL_SPEC.md", "kind": "engineering_specification"},
        ],
    }

    me.atomic_write_text(
        out_root / "cad_manifest.json",
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
    )
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Compile watertight STL parts & 1:1 panel SVG drawings for RWC Industrial Node-1."
    )
    parser.add_argument(
        "--spec",
        type=pathlib.Path,
        default=DEFAULT_SPEC_PATH,
        help="Path to hardware/node-1/specs/pinmap_and_bom.json",
    )
    parser.add_argument(
        "--out-dir",
        type=pathlib.Path,
        default=HERE,
        help="Output root directory (writes stl/, drawings/, cad_manifest.json)",
    )
    parser.add_argument(
        "--profile",
        choices=sorted(PROFILES.keys()),
        default="prototype",
        help="Enclosure wall profile (default: prototype 2.0mm FDM; sheetmetal 1.2mm 5052-H32)",
    )
    parser.add_argument("--json", action="store_true", help="Print full JSON manifest to stdout")
    args = parser.parse_args(argv)

    manifest = compile_node1_cad(
        spec_path=args.spec,
        out_root=args.out_dir,
        profile_name=args.profile,
    )
    if args.json:
        print(json.dumps(manifest, indent=2, ensure_ascii=False))
    else:
        print(
            f"Compiled RWC Industrial Node-1 CAD ({manifest['profile']}): "
            f"envelope={manifest['assembled_envelope_mm']} mm, "
            f"{len(manifest['artifacts'])} watertight STLs, "
            f"{len(manifest['cutouts'])} spec-synced panel cutouts."
        )
        for art in manifest["artifacts"]:
            m = art["mesh"]
            print(
                f"  - {art['filename']}: {m['bbox_size_mm']} mm, "
                f"{m['triangle_count']} tris, vol={m['volume_cm3']} cm3, "
                f"sha256={art['sha256'][:16]}..."
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
