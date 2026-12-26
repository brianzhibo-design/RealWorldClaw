#!/usr/bin/env python3
"""Parametric Blender 5.3.1 Cycles CAD builder & studio renderer for RWC-H1A ID-v2.

Style A — Cold Charcoal Industrial Hardware (non-toy exterior & CMF study).
Builds the complete RWC-H1A ID-v2 industrial mobile manipulator procedurally from
scratch (zero external copyrighted assets), applies Style A procedural Cycles PBR
materials, configures calibrated 3-point Leica/DJI dark obsidian studio lighting,
renders all 5 specification views, and composites a crisp footer label:
  "ID v2 Concept CAD Render · Unbuilt"

Usage:
  blender --background --python hardware/humanoid-a/id-v2/build_h1a_id_v2.py -- --samples 128
  blender --background --python hardware/humanoid-a/id-v2/build_h1a_id_v2.py -- --shots hero,head_torso --samples 48
"""

from __future__ import annotations

import argparse
import math
import os
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Euler, Matrix, Vector

FOOTER_TEXT = "ID v2 Concept CAD Render · Unbuilt"
SUBTITLE_TEXT = "RWC-H1A  |  STYLE A COLD CHARCOAL"

PALETTE: dict[str, str] = {
    "petg_cf": "#1C1E22",
    "titanium": "#7C828A",
    "gunmetal": "#34383F",
    "stainless": "#B4BAC2",
    "black_oxide": "#26292E",
    "smoked_pc": "#080A0D",
    "signal_orange": "#FF4D00",
    "studio_sweep": "#0F1115",
}


@dataclass(frozen=True)
class ShotSpec:
    shot_id: str
    filename: str
    width: int
    height: int
    location: tuple[float, float, float]
    target: tuple[float, float, float]
    lens_mm: float
    dof_fstop: float | None = None
    focus_offset: float = 0.0
    rim_boost: float = 1.0
    key_azimuth_deg: float = 0.0


SHOTS: tuple[ShotSpec, ...] = (
    ShotSpec(
        shot_id="hero",
        filename="idv2_00_hero.jpg",
        width=1920,
        height=1280,
        location=(-1.48, -2.62, 0.44),
        target=(0.0, -0.02, 0.505),
        lens_mm=58.0,
        dof_fstop=11.0,
        rim_boost=1.20,
        key_azimuth_deg=0.0,
    ),
    ShotSpec(
        shot_id="front34",
        filename="idv2_01_front34.jpg",
        width=1600,
        height=1200,
        location=(1.46, -2.54, 0.60),
        target=(0.0, -0.02, 0.505),
        lens_mm=60.0,
        dof_fstop=14.0,
        rim_boost=1.15,
        key_azimuth_deg=62.0,
    ),
    ShotSpec(
        shot_id="rear34",
        filename="idv2_02_rear34.jpg",
        width=1600,
        height=1200,
        location=(-1.48, 2.52, 0.62),
        target=(0.0, 0.02, 0.505),
        lens_mm=60.0,
        dof_fstop=14.0,
        rim_boost=1.25,
        key_azimuth_deg=178.0,
    ),
    ShotSpec(
        shot_id="head_torso",
        filename="idv2_03_head_torso_macro.jpg",
        width=1920,
        height=1200,
        location=(-0.56, -1.44, 0.87),
        target=(-0.01, -0.04, 0.825),
        lens_mm=76.0,
        dof_fstop=9.0,
        rim_boost=1.18,
        key_azimuth_deg=12.0,
    ),
    ShotSpec(
        shot_id="wrist_base",
        filename="idv2_04_wrist_base_detail.jpg",
        width=1920,
        height=1200,
        location=(-1.04, -1.26, 0.36),
        target=(-0.105, -0.140, 0.255),
        lens_mm=52.0,
        dof_fstop=16.0,
        rim_boost=1.22,
        key_azimuth_deg=-10.0,
    ),
)


# ---------------------------------------------------------------------------
# Color & math utilities
# ---------------------------------------------------------------------------


def srgb_channel_to_linear(c: float) -> float:
    if c <= 0.04045:
        return c / 12.92
    return ((c + 0.055) / 1.055) ** 2.4


def hex_to_linear_rgba(hex_code: str, alpha: float = 1.0) -> tuple[float, float, float, float]:
    code = hex_code.lstrip("#")
    r = srgb_channel_to_linear(int(code[0:2], 16) / 255.0)
    g = srgb_channel_to_linear(int(code[2:4], 16) / 255.0)
    b = srgb_channel_to_linear(int(code[4:6], 16) / 255.0)
    return (r, g, b, alpha)


def srgb_array_to_linear(arr: np.ndarray) -> np.ndarray:
    arr = np.clip(arr, 0.0, 1.0)
    return np.where(arr <= 0.04045, arr / 12.92, np.power((arr + 0.055) / 1.055, 2.4))


def octagon_profile(
    rx: float,
    ry: float,
    chamfer: float,
    z: float,
    y_offset: float = 0.0,
    x_offset: float = 0.0,
) -> list[tuple[float, float, float]]:
    """Return 8-vertex CCW chamfered-rectangle cross-section in XY at elevation z."""
    cx = min(chamfer, rx * 0.65)
    cy = min(chamfer, ry * 0.65)
    pts = [
        (rx - cx, -ry),
        (rx, -ry + cy),
        (rx, ry - cy),
        (rx - cx, ry),
        (-rx + cx, ry),
        (-rx, ry - cy),
        (-rx, -ry + cy),
        (-rx + cx, -ry),
    ]
    return [(x + x_offset, y + y_offset, z) for (x, y) in pts]


def trapezoid_profile(
    rx_front: float,
    rx_rear: float,
    y_front: float,
    y_rear: float,
    chamfer_f: float,
    chamfer_r: float,
    z: float,
) -> list[tuple[float, float, float]]:
    """Return 8-vertex CCW chamfered trapezoidal cross-section (front at y_front < 0)."""
    cf = min(chamfer_f, rx_front * 0.55)
    cr = min(chamfer_r, rx_rear * 0.55)
    pts = [
        (rx_front - cf, y_front),
        (rx_front, y_front + cf),
        (rx_rear, y_rear - cr),
        (rx_rear - cr, y_rear),
        (-rx_rear + cr, y_rear),
        (-rx_rear, y_rear - cr),
        (-rx_front, y_front + cf),
        (-rx_front + cf, y_front),
    ]
    return [(x, y, z) for (x, y) in pts]


# ---------------------------------------------------------------------------
# Scene & collection setup
# ---------------------------------------------------------------------------


def clear_scene() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    for col in list(bpy.data.collections):
        bpy.data.collections.remove(col)
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    for mesh in list(bpy.data.meshes):
        bpy.data.meshes.remove(mesh)
    for mat in list(bpy.data.materials):
        bpy.data.materials.remove(mat)


def get_or_create_collection(name: str, parent: bpy.types.Collection | None = None) -> bpy.types.Collection:
    if name in bpy.data.collections:
        return bpy.data.collections[name]
    col = bpy.data.collections.new(name)
    if parent is None:
        bpy.context.scene.collection.children.link(col)
    else:
        parent.children.link(col)
    return col


# ---------------------------------------------------------------------------
# Procedural Style A PBR Materials (Blender 5.3.1 Cycles — Explicit RGBA Sockets)
# ---------------------------------------------------------------------------


def _new_material(name: str) -> tuple[bpy.types.Material, bpy.types.NodeTree, bpy.types.ShaderNode]:
    mat = bpy.data.materials.new(name=name)
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (650, 0)
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (300, 0)
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat, nt, bsdf


def _add_rgba_mix(
    nt: bpy.types.NodeTree,
    hex_a: str,
    hex_b: str,
    fac_socket: bpy.types.NodeSocket,
    location: tuple[int, int] = (-120, 240),
) -> bpy.types.NodeSocket:
    """Create a Blender 4/5-safe RGBA ShaderNodeMix using explicit RGBA socket lookup."""
    mix = nt.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.clamp_result = True
    mix.location = location

    rgba_inputs = [s for s in mix.inputs if s.type == "RGBA"]
    rgba_outputs = [s for s in mix.outputs if s.type == "RGBA"]
    rgba_inputs[0].default_value = hex_to_linear_rgba(hex_a)
    rgba_inputs[1].default_value = hex_to_linear_rgba(hex_b)
    nt.links.new(fac_socket, mix.inputs[0])
    return rgba_outputs[0]


def _add_tex_coord(nt: bpy.types.NodeTree) -> bpy.types.NodeSocket:
    tc = nt.nodes.new("ShaderNodeTexCoord")
    tc.location = (-780, 0)
    return tc.outputs["Object"]


def build_materials() -> dict[str, bpy.types.Material]:
    mats: dict[str, bpy.types.Material] = {}

    # 1. PETG-CF / PA12-CF Matte Carbon-Fiber Polymer (#1C1E22, roughness ~0.50)
    m, nt, bsdf = _new_material("MAT_PETG_CF")
    coord = _add_tex_coord(nt)
    noise_macro = nt.nodes.new("ShaderNodeTexNoise")
    noise_macro.location = (-520, 220)
    noise_macro.inputs["Scale"].default_value = 560.0
    noise_macro.inputs["Detail"].default_value = 8.0
    noise_macro.inputs["Roughness"].default_value = 0.68
    nt.links.new(coord, noise_macro.inputs["Vector"])

    vor = nt.nodes.new("ShaderNodeTexVoronoi")
    vor.location = (-520, -40)
    vor.inputs["Scale"].default_value = 1600.0
    vor.inputs["Randomness"].default_value = 0.92
    nt.links.new(coord, vor.inputs["Vector"])

    # Deep stealth charcoal carbon centered strictly around #1C1E22
    cf_color_out = _add_rgba_mix(nt, "#16181C", "#21242A", noise_macro.outputs["Fac"], (-120, 260))
    nt.links.new(cf_color_out, bsdf.inputs["Base Color"])

    map_rough = nt.nodes.new("ShaderNodeMapRange")
    map_rough.location = (-120, 40)
    map_rough.inputs["From Min"].default_value = 0.20
    map_rough.inputs["From Max"].default_value = 0.80
    map_rough.inputs["To Min"].default_value = 0.46
    map_rough.inputs["To Max"].default_value = 0.56
    nt.links.new(noise_macro.outputs["Fac"], map_rough.inputs["Value"])
    nt.links.new(map_rough.outputs["Result"], bsdf.inputs["Roughness"])

    # Subtle chopped-carbon micro-flake glint
    map_flake = nt.nodes.new("ShaderNodeMapRange")
    map_flake.location = (-120, -140)
    map_flake.inputs["From Min"].default_value = 0.0
    map_flake.inputs["From Max"].default_value = 0.28
    map_flake.inputs["To Min"].default_value = 0.12
    map_flake.inputs["To Max"].default_value = 0.01
    nt.links.new(vor.outputs["Distance"], map_flake.inputs["Value"])
    nt.links.new(map_flake.outputs["Result"], bsdf.inputs["Metallic"])

    mix_bump = nt.nodes.new("ShaderNodeMath")
    mix_bump.operation = "MULTIPLY_ADD"
    mix_bump.location = (-160, -320)
    mix_bump.inputs[1].default_value = 0.65
    nt.links.new(noise_macro.outputs["Fac"], mix_bump.inputs[0])
    nt.links.new(vor.outputs["Distance"], mix_bump.inputs[2])

    bump = nt.nodes.new("ShaderNodeBump")
    bump.location = (80, -280)
    bump.inputs["Strength"].default_value = 0.16
    bump.inputs["Distance"].default_value = 0.00018
    nt.links.new(mix_bump.outputs["Value"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])

    bsdf.inputs["Specular IOR Level"].default_value = 0.36
    bsdf.inputs["Coat Weight"].default_value = 0.05
    bsdf.inputs["Coat Roughness"].default_value = 0.40
    mats["petg_cf"] = m

    # 2. Dark Technical Micro-Woven Carbon (1U Bay Faceplates)
    m, nt, bsdf = _new_material("MAT_CF_WEAVE")
    coord = _add_tex_coord(nt)
    wave_a = nt.nodes.new("ShaderNodeTexWave")
    wave_a.location = (-500, 140)
    wave_a.wave_type = "BANDS"
    wave_a.bands_direction = "DIAGONAL"
    wave_a.inputs["Scale"].default_value = 420.0
    wave_a.inputs["Distortion"].default_value = 0.0
    nt.links.new(coord, wave_a.inputs["Vector"])

    checker = nt.nodes.new("ShaderNodeTexChecker")
    checker.location = (-500, -100)
    checker.inputs["Scale"].default_value = 1400.0
    nt.links.new(coord, checker.inputs["Vector"])

    weave_col_out = _add_rgba_mix(nt, "#111317", "#1E222A", checker.outputs["Fac"], (-120, 180))
    nt.links.new(weave_col_out, bsdf.inputs["Base Color"])

    map_wr = nt.nodes.new("ShaderNodeMapRange")
    map_wr.location = (-120, -20)
    map_wr.inputs["To Min"].default_value = 0.30
    map_wr.inputs["To Max"].default_value = 0.45
    nt.links.new(checker.outputs["Fac"], map_wr.inputs["Value"])
    nt.links.new(map_wr.outputs["Result"], bsdf.inputs["Roughness"])

    bump_w = nt.nodes.new("ShaderNodeBump")
    bump_w.location = (80, -220)
    bump_w.inputs["Strength"].default_value = 0.08
    bump_w.inputs["Distance"].default_value = 0.00010
    nt.links.new(wave_a.outputs["Fac"], bump_w.inputs["Height"])
    nt.links.new(bump_w.outputs["Normal"], bsdf.inputs["Normal"])

    bsdf.inputs["Metallic"].default_value = 0.12
    bsdf.inputs["Coat Weight"].default_value = 0.14
    bsdf.inputs["Coat Roughness"].default_value = 0.28
    mats["cf_weave"] = m

    # 3. Bead-Blasted Titanium Gray Anodized Aluminum (#7C828A, metallic 0.92, rough 0.28)
    m, nt, bsdf = _new_material("MAT_TITANIUM")
    coord = _add_tex_coord(nt)
    noise_t = nt.nodes.new("ShaderNodeTexNoise")
    noise_t.location = (-440, 0)
    noise_t.inputs["Scale"].default_value = 2100.0
    noise_t.inputs["Detail"].default_value = 6.0
    nt.links.new(coord, noise_t.inputs["Vector"])

    bsdf.inputs["Base Color"].default_value = hex_to_linear_rgba("#8A919B")
    bsdf.inputs["Metallic"].default_value = 0.93
    bsdf.inputs["Anisotropic"].default_value = 0.22

    map_tr = nt.nodes.new("ShaderNodeMapRange")
    map_tr.location = (-120, 40)
    map_tr.inputs["From Min"].default_value = 0.25
    map_tr.inputs["From Max"].default_value = 0.75
    map_tr.inputs["To Min"].default_value = 0.23
    map_tr.inputs["To Max"].default_value = 0.31
    nt.links.new(noise_t.outputs["Fac"], map_tr.inputs["Value"])
    nt.links.new(map_tr.outputs["Result"], bsdf.inputs["Roughness"])

    bump_t = nt.nodes.new("ShaderNodeBump")
    bump_t.location = (80, -180)
    bump_t.inputs["Strength"].default_value = 0.055
    bump_t.inputs["Distance"].default_value = 0.00008
    nt.links.new(noise_t.outputs["Fac"], bump_t.inputs["Height"])
    nt.links.new(bump_t.outputs["Normal"], bsdf.inputs["Normal"])
    mats["titanium"] = m

    # 4. Dark Gunmetal Anodized Aluminum (#34383F, metallic 0.92, rough 0.28)
    m, nt, bsdf = _new_material("MAT_GUNMETAL")
    coord = _add_tex_coord(nt)
    noise_g = nt.nodes.new("ShaderNodeTexNoise")
    noise_g.location = (-440, 0)
    noise_g.inputs["Scale"].default_value = 1650.0
    noise_g.inputs["Detail"].default_value = 6.0
    nt.links.new(coord, noise_g.inputs["Vector"])

    bsdf.inputs["Base Color"].default_value = hex_to_linear_rgba(PALETTE["gunmetal"])
    bsdf.inputs["Metallic"].default_value = 0.92
    bsdf.inputs["Anisotropic"].default_value = 0.28

    map_gr = nt.nodes.new("ShaderNodeMapRange")
    map_gr.location = (-120, 40)
    map_gr.inputs["From Min"].default_value = 0.25
    map_gr.inputs["From Max"].default_value = 0.75
    map_gr.inputs["To Min"].default_value = 0.24
    map_gr.inputs["To Max"].default_value = 0.32
    nt.links.new(noise_g.outputs["Fac"], map_gr.inputs["Value"])
    nt.links.new(map_gr.outputs["Result"], bsdf.inputs["Roughness"])

    bump_g = nt.nodes.new("ShaderNodeBump")
    bump_g.location = (80, -180)
    bump_g.inputs["Strength"].default_value = 0.05
    bump_g.inputs["Distance"].default_value = 0.00008
    nt.links.new(noise_g.outputs["Fac"], bump_g.inputs["Height"])
    nt.links.new(bump_g.outputs["Normal"], bsdf.inputs["Normal"])
    mats["gunmetal"] = m

    # 5. Machined 304 Stainless Hardware (#B4BAC2)
    m, nt, bsdf = _new_material("MAT_STAINLESS")
    bsdf.inputs["Base Color"].default_value = hex_to_linear_rgba("#C2C8D0")
    bsdf.inputs["Metallic"].default_value = 0.97
    bsdf.inputs["Roughness"].default_value = 0.17
    bsdf.inputs["Anisotropic"].default_value = 0.35
    mats["stainless"] = m

    # 6. Black-Oxide Steel / Counterbore Recesses (#26292E)
    m, nt, bsdf = _new_material("MAT_BLACK_OXIDE")
    bsdf.inputs["Base Color"].default_value = hex_to_linear_rgba("#1E2126")
    bsdf.inputs["Metallic"].default_value = 0.88
    bsdf.inputs["Roughness"].default_value = 0.30
    mats["black_oxide"] = m

    # 7. Deep Matte Optical Bench / Shadow Parting Grooves
    m, nt, bsdf = _new_material("MAT_OPTICAL_BENCH")
    bsdf.inputs["Base Color"].default_value = hex_to_linear_rgba("#07090C")
    bsdf.inputs["Metallic"].default_value = 0.15
    bsdf.inputs["Roughness"].default_value = 0.82
    mats["optical_bench"] = m

    # 8. Flush Dark Smoked Polycarbonate Optical Visor (#080A0D, rough 0.05, IOR 1.58)
    # Physical architectural tinted smoked glazing: ~18% linear transmission so multi-coated stereo optics
    # and the recessed amber hairline status slit read subtly behind deep liquid obsidian smoked glass!
    m = bpy.data.materials.new(name="MAT_SMOKED_PC")
    nt = m.node_tree
    nt.nodes.clear()
    out_s = nt.nodes.new("ShaderNodeOutputMaterial")
    out_s.location = (520, 0)
    mix_sh = nt.nodes.new("ShaderNodeMixShader")
    mix_sh.location = (280, 0)
    transp = nt.nodes.new("ShaderNodeBsdfTransparent")
    transp.location = (-40, 120)
    # 2-surface pane transmission: ~0.44 linear per face -> ~19% one-way / dark smoked obsidian tint
    transp.inputs["Color"].default_value = hex_to_linear_rgba("#AAB4C2")
    glossy = nt.nodes.new("ShaderNodeBsdfGlossy")
    glossy.location = (-40, -100)
    glossy.inputs["Color"].default_value = hex_to_linear_rgba("#9AA6B8")
    glossy.inputs["Roughness"].default_value = 0.045
    fresnel = nt.nodes.new("ShaderNodeFresnel")
    fresnel.location = (-280, 220)
    fresnel.inputs["IOR"].default_value = 1.58
    clamp_f = nt.nodes.new("ShaderNodeMapRange")
    clamp_f.location = (-40, 260)
    clamp_f.clamp = True
    clamp_f.inputs["From Min"].default_value = 0.0
    clamp_f.inputs["From Max"].default_value = 1.0
    clamp_f.inputs["To Min"].default_value = 0.06
    clamp_f.inputs["To Max"].default_value = 0.34
    nt.links.new(fresnel.outputs["Fac"], clamp_f.inputs["Value"])
    nt.links.new(clamp_f.outputs["Result"], mix_sh.inputs["Fac"])
    nt.links.new(transp.outputs["BSDF"], mix_sh.inputs[1])
    nt.links.new(glossy.outputs["BSDF"], mix_sh.inputs[2])
    nt.links.new(mix_sh.outputs["Shader"], out_s.inputs["Surface"])
    mats["smoked_pc"] = m

    # 9. Multi-Coated Dark Stereo Camera Lens Glass (Leica APO thin-film coating)
    m, nt, bsdf = _new_material("MAT_LENS_GLASS")
    bsdf.inputs["Base Color"].default_value = hex_to_linear_rgba("#0B1F40")
    bsdf.inputs["Metallic"].default_value = 0.45
    bsdf.inputs["Roughness"].default_value = 0.025
    bsdf.inputs["IOR"].default_value = 1.54
    bsdf.inputs["Coat Weight"].default_value = 1.0
    bsdf.inputs["Coat Roughness"].default_value = 0.015
    bsdf.inputs["Thin Film Thickness"].default_value = 440.0
    bsdf.inputs["Thin Film IOR"].default_value = 1.38
    mats["lens_glass"] = m

    # 10. Signal Orange #FF4D00 (RAL 2009) — AgX-calibrated vivid industrial safety orange
    m, nt, bsdf = _new_material("MAT_SIGNAL_ORANGE")
    coord = _add_tex_coord(nt)
    noise_o = nt.nodes.new("ShaderNodeTexNoise")
    noise_o.location = (-440, 0)
    noise_o.inputs["Scale"].default_value = 950.0
    noise_o.inputs["Detail"].default_value = 5.0
    nt.links.new(coord, noise_o.inputs["Vector"])

    # Slightly deepened linear orange compensates AgX highlight roll-off so RAL 2009 stays electric, never peach
    bsdf.inputs["Base Color"].default_value = (0.96, 0.066, 0.001, 1.0)
    bsdf.inputs["Metallic"].default_value = 0.02
    bsdf.inputs["Roughness"].default_value = 0.38
    bsdf.inputs["Specular IOR Level"].default_value = 0.34
    bsdf.inputs["Coat Weight"].default_value = 0.10
    bsdf.inputs["Coat Roughness"].default_value = 0.28
    bump_o = nt.nodes.new("ShaderNodeBump")
    bump_o.location = (80, -180)
    bump_o.inputs["Strength"].default_value = 0.04
    bump_o.inputs["Distance"].default_value = 0.0001
    nt.links.new(noise_o.outputs["Fac"], bump_o.inputs["Height"])
    nt.links.new(bump_o.outputs["Normal"], bsdf.inputs["Normal"])
    mats["signal_orange"] = m

    # 11. Restrained Optical Amber Hairline Status Slit (calibrated to shine subtly through smoked visor)
    m, nt, bsdf = _new_material("MAT_AMBER_SLIT")
    bsdf.inputs["Base Color"].default_value = hex_to_linear_rgba("#FF5200")
    bsdf.inputs["Emission Color"].default_value = (1.0, 0.14, 0.004, 1.0)
    bsdf.inputs["Emission Strength"].default_value = 12.0
    bsdf.inputs["Roughness"].default_value = 0.16
    mats["amber_slit"] = m

    # 12. Matte Vulcanized Elastomer / Cable Braid / Tire Rollers
    m, nt, bsdf = _new_material("MAT_RUBBER")
    coord = _add_tex_coord(nt)
    noise_r = nt.nodes.new("ShaderNodeTexNoise")
    noise_r.location = (-440, 0)
    noise_r.inputs["Scale"].default_value = 820.0
    noise_r.inputs["Detail"].default_value = 8.0
    nt.links.new(coord, noise_r.inputs["Vector"])

    bsdf.inputs["Base Color"].default_value = hex_to_linear_rgba("#111317")
    bsdf.inputs["Metallic"].default_value = 0.0
    bsdf.inputs["Roughness"].default_value = 0.80
    bsdf.inputs["Specular IOR Level"].default_value = 0.20
    bump_r = nt.nodes.new("ShaderNodeBump")
    bump_r.location = (80, -180)
    bump_r.inputs["Strength"].default_value = 0.14
    bump_r.inputs["Distance"].default_value = 0.00024
    nt.links.new(noise_r.outputs["Fac"], bump_r.inputs["Height"])
    nt.links.new(bump_r.outputs["Normal"], bsdf.inputs["Normal"])
    mats["rubber"] = m

    # 13. Dark Obsidian Studio Sweep (#0F1115) — silky dark obsidian w/ smooth radial studio vignette, ZERO floor hotspot!
    m, nt, bsdf = _new_material("MAT_STUDIO_SWEEP")
    tc = nt.nodes.new("ShaderNodeTexCoord")
    tc.location = (-740, 120)
    vlen = nt.nodes.new("ShaderNodeVectorMath")
    vlen.operation = "LENGTH"
    vlen.location = (-520, 120)
    nt.links.new(tc.outputs["Object"], vlen.inputs[0])
    vmap = nt.nodes.new("ShaderNodeMapRange")
    vmap.clamp = True
    vmap.location = (-320, 120)
    vmap.inputs["From Min"].default_value = 0.25
    vmap.inputs["From Max"].default_value = 2.80
    vmap.inputs["To Min"].default_value = 0.0
    vmap.inputs["To Max"].default_value = 1.0
    nt.links.new(vlen.outputs["Value"], vmap.inputs["Value"])
    sweep_col = _add_rgba_mix(nt, "#14171E", "#0A0C10", vmap.outputs["Result"], (-100, 140))
    nt.links.new(sweep_col, bsdf.inputs["Base Color"])
    bsdf.inputs["Metallic"].default_value = 0.0
    bsdf.inputs["Roughness"].default_value = 0.90
    bsdf.inputs["Specular IOR Level"].default_value = 0.05
    mats["studio"] = m

    return mats


# ---------------------------------------------------------------------------
# BMesh CAD Geometry Helpers
# ---------------------------------------------------------------------------


def finalize_mesh(
    name: str,
    bm: bmesh.types.BMesh,
    mat: bpy.types.Material,
    col: bpy.types.Collection,
    *,
    smooth: bool = True,
    weighted_normal: bool = True,
    edge_split_deg: float | None = None,
    matrix: Matrix | None = None,
) -> bpy.types.Object:
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()

    if smooth:
        for poly in mesh.polygons:
            poly.use_smooth = True

    obj = bpy.data.objects.new(name, mesh)
    col.objects.link(obj)
    obj.data.materials.append(mat)
    if matrix is not None:
        obj.matrix_world = matrix

    if edge_split_deg is not None:
        es = obj.modifiers.new("EdgeSplit", "EDGE_SPLIT")
        es.use_edge_angle = True
        es.split_angle = math.radians(edge_split_deg)
    elif weighted_normal and smooth:
        wn = obj.modifiers.new("WeightedNormal", "WEIGHTED_NORMAL")
        wn.mode = "FACE_AREA"
        wn.weight = 100
        wn.keep_sharp = False

    return obj


def add_box(
    name: str,
    size: tuple[float, float, float],
    center: tuple[float, float, float],
    mat: bpy.types.Material,
    col: bpy.types.Collection,
    *,
    rot_deg: tuple[float, float, float] = (0.0, 0.0, 0.0),
    bevel: float = 0.002,
    segments: int = 2,
    world_matrix: Matrix | None = None,
) -> bpy.types.Object:
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=Vector(size), verts=bm.verts[:])
    if bevel > 0.0:
        bmesh.ops.bevel(
            bm,
            geom=bm.edges[:],
            offset=bevel,
            offset_type="OFFSET",
            segments=segments,
            profile=0.5,
            affect="EDGES",
            clamp_overlap=True,
        )
    local_mat = Matrix.Translation(Vector(center)) @ Euler(
        tuple(math.radians(a) for a in rot_deg), "XYZ"
    ).to_matrix().to_4x4()
    final_mat = (world_matrix @ local_mat) if world_matrix is not None else local_mat
    return finalize_mesh(name, bm, mat, col, smooth=True, weighted_normal=True, matrix=final_mat)


def add_loft(
    name: str,
    profiles: list[list[tuple[float, float, float]]],
    mat: bpy.types.Material,
    col: bpy.types.Collection,
    *,
    bevel: float = 0.0018,
    segments: int = 2,
    cap_ends: bool = True,
    world_matrix: Matrix | None = None,
) -> bpy.types.Object:
    bm = bmesh.new()
    rings: list[list[bmesh.types.BMVert]] = []
    for prof in profiles:
        rings.append([bm.verts.new(Vector(p)) for p in prof])

    n_pts = len(rings[0])
    for r_idx in range(len(rings) - 1):
        r0 = rings[r_idx]
        r1 = rings[r_idx + 1]
        for i in range(n_pts):
            j = (i + 1) % n_pts
            bm.faces.new((r0[i], r0[j], r1[j], r1[i]))

    if cap_ends:
        bm.faces.new(list(reversed(rings[0])))
        bm.faces.new(rings[-1])

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    if bevel > 0.0:
        bmesh.ops.bevel(
            bm,
            geom=bm.edges[:],
            offset=bevel,
            offset_type="OFFSET",
            segments=segments,
            profile=0.5,
            affect="EDGES",
            clamp_overlap=True,
        )
    return finalize_mesh(name, bm, mat, col, smooth=True, weighted_normal=True, matrix=world_matrix)


def add_cyl(
    name: str,
    radius: float,
    depth: float,
    center: tuple[float, float, float],
    mat: bpy.types.Material,
    col: bpy.types.Collection,
    *,
    rot_deg: tuple[float, float, float] = (0.0, 0.0, 0.0),
    verts: int = 48,
    bevel: float = 0.0012,
    segments: int = 2,
    radius2: float | None = None,
    world_matrix: Matrix | None = None,
) -> bpy.types.Object:
    bm = bmesh.new()
    r2 = radius if radius2 is None else radius2
    bmesh.ops.create_cone(
        bm,
        cap_ends=True,
        cap_tris=False,
        segments=verts,
        radius1=radius,
        radius2=r2,
        depth=depth,
    )
    if bevel > 0.0:
        cap_edges = [e for e in bm.edges if len(e.link_faces) == 2 and e.calc_face_angle(0.0) > math.radians(35)]
        if cap_edges:
            bmesh.ops.bevel(
                bm,
                geom=cap_edges,
                offset=bevel,
                offset_type="OFFSET",
                segments=segments,
                profile=0.5,
                affect="EDGES",
                clamp_overlap=True,
            )
    local_mat = Matrix.Translation(Vector(center)) @ Euler(
        tuple(math.radians(a) for a in rot_deg), "XYZ"
    ).to_matrix().to_4x4()
    final_mat = (world_matrix @ local_mat) if world_matrix is not None else local_mat
    return finalize_mesh(name, bm, mat, col, smooth=True, weighted_normal=True, matrix=final_mat)


def add_ring_frame(
    name: str,
    outer_profile_2d: list[tuple[float, float]],
    inner_profile_2d: list[tuple[float, float]],
    z0: float,
    z1: float,
    mat: bpy.types.Material,
    col: bpy.types.Collection,
    *,
    bevel: float = 0.0016,
    segments: int = 2,
    world_matrix: Matrix | None = None,
) -> bpy.types.Object:
    """Create a closed extruded hollow perimeter rail / guard frame."""
    bm = bmesh.new()
    n = len(outer_profile_2d)
    ob = [bm.verts.new((x, y, z0)) for (x, y) in outer_profile_2d]
    ot = [bm.verts.new((x, y, z1)) for (x, y) in outer_profile_2d]
    ib = [bm.verts.new((x, y, z0)) for (x, y) in inner_profile_2d]
    it = [bm.verts.new((x, y, z1)) for (x, y) in inner_profile_2d]

    for i in range(n):
        j = (i + 1) % n
        bm.faces.new((ob[i], ob[j], ot[j], ot[i]))
        bm.faces.new((ib[j], ib[i], it[i], it[j]))
        bm.faces.new((ot[i], ot[j], it[j], it[i]))
        bm.faces.new((ib[i], ib[j], ob[j], ob[i]))

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    if bevel > 0.0:
        bmesh.ops.bevel(
            bm,
            geom=bm.edges[:],
            offset=bevel,
            offset_type="OFFSET",
            segments=segments,
            profile=0.5,
            affect="EDGES",
            clamp_overlap=True,
        )
    return finalize_mesh(name, bm, mat, col, smooth=True, weighted_normal=True, matrix=world_matrix)


def add_tube(
    name: str,
    points: list[tuple[float, float, float]],
    radius: float,
    mat: bpy.types.Material,
    col: bpy.types.Collection,
    *,
    world_matrix: Matrix | None = None,
) -> bpy.types.Object:
    curve = bpy.data.curves.new(name=name, type="CURVE")
    curve.dimensions = "3D"
    curve.bevel_depth = radius
    curve.bevel_resolution = 6
    curve.use_fill_caps = True
    spline = curve.splines.new("POLY")
    spline.points.add(len(points) - 1)
    for idx, pt in enumerate(points):
        spline.points[idx].co = (pt[0], pt[1], pt[2], 1.0)
    spline.use_smooth = True
    obj = bpy.data.objects.new(name, curve)
    col.objects.link(obj)
    obj.data.materials.append(mat)
    if world_matrix is not None:
        obj.matrix_world = world_matrix
    return obj


def add_m3_screw(
    name: str,
    pos: tuple[float, float, float],
    normal: tuple[float, float, float],
    mats: dict[str, bpy.types.Material],
    col: bpy.types.Collection,
    *,
    scale: float = 1.0,
    stainless: bool = True,
    world_matrix: Matrix | None = None,
) -> None:
    """Place a realistic ISO 4762 M3 socket-head cap screw with chamfered counterbore & hex cavity."""
    n_vec = Vector(normal).normalized()
    quat = Vector((0.0, 0.0, 1.0)).rotation_difference(n_vec)
    base_m = Matrix.Translation(Vector(pos)) @ quat.to_matrix().to_4x4()
    if world_matrix is not None:
        base_m = world_matrix @ base_m

    r_bore = 0.0044 * scale
    r_head = 0.0030 * scale
    h_head = 0.0020 * scale
    r_hex = 0.0016 * scale

    add_cyl(
        f"{name}_bore",
        radius=r_bore,
        depth=0.0009 * scale,
        center=(0.0, 0.0, 0.0002 * scale),
        mat=mats["black_oxide"],
        col=col,
        verts=24,
        bevel=0.0003 * scale,
        segments=1,
        world_matrix=base_m,
    )
    add_cyl(
        f"{name}_head",
        radius=r_head,
        depth=h_head,
        center=(0.0, 0.0, 0.0007 * scale),
        mat=mats["stainless"] if stainless else mats["black_oxide"],
        col=col,
        verts=24,
        bevel=0.00045 * scale,
        segments=2,
        world_matrix=base_m,
    )
    add_cyl(
        f"{name}_hex",
        radius=r_hex,
        depth=0.0007 * scale,
        center=(0.0, 0.0, 0.00155 * scale),
        mat=mats["optical_bench"],
        col=col,
        verts=6,
        bevel=0.0,
        world_matrix=base_m,
    )


# ---------------------------------------------------------------------------
# Sub-Assembly 1: Low-Slung Monolithic Chamfered Octagonal AMR Base
# ---------------------------------------------------------------------------


def build_amr_base(mats: dict[str, bpy.types.Material], root_col: bpy.types.Collection) -> None:
    col = get_or_create_collection("01_AMR_Base", root_col)

    # 1. Lower chamfered gunmetal under-chassis belly tub (Z = 0.022 .. 0.066)
    belly_profs = [
        octagon_profile(0.118, 0.148, 0.036, 0.022),
        octagon_profile(0.142, 0.172, 0.044, 0.044),
        octagon_profile(0.168, 0.186, 0.052, 0.066),
    ]
    add_loft("AMR_Belly_Skid", belly_profs, mats["gunmetal"], col, bevel=0.0022)

    lower_hull = [
        octagon_profile(0.176, 0.188, 0.058, 0.064),
        octagon_profile(0.184, 0.194, 0.062, 0.090),
    ]
    add_loft("AMR_Lower_Deck", lower_hull, mats["petg_cf"], col, bevel=0.0022)

    # 2. 4 Recessed Heavy-Duty Industrial Omni/Mecanum Drive Wheel Pods (zero protruding corner slabs!)
    # Exact floor contact: center Z = 0.048, outer roller envelope radius = 0.048 -> min Z = 0.000 m!
    wheel_r_outer = 0.048
    roller_r = 0.0115
    roller_ring_r = wheel_r_outer - roller_r
    wheel_positions = [
        ("FL", +0.158, -0.110, +1.0),
        ("FR", -0.158, -0.110, -1.0),
        ("RL", +0.158, +0.110, +1.0),
        ("RR", -0.158, +0.110, -1.0),
    ]
    for tag, wx, wy, side in wheel_positions:
        wm = Matrix.Translation(Vector((wx, wy, wheel_r_outer)))

        add_box(
            f"Wheel_{tag}_Knuckle",
            size=(0.046, 0.052, 0.042),
            center=(-side * 0.034, 0.0, 0.012),
            mat=mats["gunmetal"],
            col=col,
            bevel=0.0024,
            world_matrix=wm,
        )
        add_cyl(
            f"Wheel_{tag}_Axle",
            radius=0.016,
            depth=0.056,
            center=(-side * 0.015, 0.0, 0.0),
            rot_deg=(0.0, 90.0, 0.0),
            mat=mats["titanium"],
            col=col,
            verts=32,
            bevel=0.001,
            world_matrix=wm,
        )
        add_cyl(
            f"Wheel_{tag}_CoreDrum",
            radius=0.034,
            depth=0.042,
            center=(0.0, 0.0, 0.0),
            rot_deg=(0.0, 90.0, 0.0),
            mat=mats["gunmetal"],
            col=col,
            verts=40,
            bevel=0.0015,
            world_matrix=wm,
        )
        add_cyl(
            f"Wheel_{tag}_TireBand",
            radius=0.041,
            depth=0.034,
            center=(0.0, 0.0, 0.0),
            rot_deg=(0.0, 90.0, 0.0),
            mat=mats["rubber"],
            col=col,
            verts=40,
            bevel=0.002,
            world_matrix=wm,
        )
        n_rollers = 12
        for k in range(n_rollers):
            theta = -math.pi / 2.0 + (2.0 * math.pi * k / n_rollers)
            ry = roller_ring_r * math.cos(theta)
            rz = roller_ring_r * math.sin(theta)
            rm = (
                wm
                @ Matrix.Translation(Vector((0.0, ry, rz)))
                @ Euler((theta, 0.0, 0.0), "XYZ").to_matrix().to_4x4()
            )
            add_cyl(
                f"Wheel_{tag}_Roller_{k:02d}",
                radius=roller_r,
                depth=0.038,
                center=(0.0, 0.0, 0.0),
                rot_deg=(0.0, 90.0, 16.0 * side),
                mat=mats["rubber"],
                col=col,
                verts=20,
                bevel=0.0028,
                segments=2,
                world_matrix=rm,
            )

        # Precision bead-blasted titanium outer hub cap + 6x stainless M3 bolts
        add_cyl(
            f"Wheel_{tag}_RimFlange",
            radius=0.032,
            depth=0.007,
            center=(side * 0.020, 0.0, 0.0),
            rot_deg=(0.0, 90.0, 0.0),
            mat=mats["titanium"],
            col=col,
            verts=40,
            bevel=0.0014,
            world_matrix=wm,
        )
        add_cyl(
            f"Wheel_{tag}_CenterCap",
            radius=0.0155,
            depth=0.008,
            center=(side * 0.0235, 0.0, 0.0),
            rot_deg=(0.0, 90.0, 0.0),
            mat=mats["gunmetal"],
            col=col,
            verts=32,
            bevel=0.0014,
            world_matrix=wm,
        )
        for b in range(6):
            ang = math.radians(b * 60.0 + 15.0)
            by = 0.0235 * math.cos(ang)
            bz = 0.0235 * math.sin(ang)
            add_m3_screw(
                f"Wheel_{tag}_Bolt_{b}",
                pos=(side * 0.0238, by, bz),
                normal=(side, 0.0, 0.0),
                mats=mats,
                col=col,
                scale=0.84,
                world_matrix=wm,
            )

    # 3. Wrap-Around Bead-Blasted Titanium Bumper Guard Rail (Z = 0.058 .. 0.089)
    rx_b, ry_b, ch_b = 0.200, 0.204, 0.066
    bumper_outer = [(x, y) for (x, y, _) in octagon_profile(rx_b, ry_b, ch_b, 0.0)]
    bumper_inner = [(x, y) for (x, y, _) in octagon_profile(rx_b - 0.015, ry_b - 0.015, ch_b - 0.005, 0.0)]
    add_ring_frame(
        "AMR_Titanium_Bumper_Rail",
        bumper_outer,
        bumper_inner,
        z0=0.058,
        z1=0.089,
        mat=mats["titanium"],
        col=col,
        bevel=0.0028,
        segments=2,
    )
    # Flush elastomer corner impact pads hugging exact 45-deg octagonal corner facets!
    for idx, (sx, sy) in enumerate([(-1, -1), (1, -1), (1, 1), (-1, 1)]):
        ang_z = math.degrees(math.atan2(-sx, sy))
        nx, ny = sx * 0.70710678, sy * 0.70710678
        mx = sx * (rx_b - ch_b * 0.5)
        my = sy * (ry_b - ch_b * 0.5)
        add_box(
            f"AMR_Bumper_Pad_{idx}",
            size=(0.066, 0.009, 0.026),
            center=(mx + nx * 0.0032, my + ny * 0.0032, 0.0735),
            rot_deg=(0.0, 0.0, ang_z),
            mat=mats["rubber"],
            col=col,
            bevel=0.0022,
        )
        add_box(
            f"AMR_Bumper_Mount_{idx}",
            size=(0.022, 0.020, 0.016),
            center=(mx - nx * 0.015, my - ny * 0.015, 0.0735),
            rot_deg=(0.0, 0.0, ang_z),
            mat=mats["black_oxide"],
            col=col,
            bevel=0.0012,
        )
        tx, ty = -ny, nx
        for s_off in (-0.020, 0.020):
            add_m3_screw(
                f"AMR_Bumper_Screw_{idx}_{int(s_off * 1000)}",
                pos=(mx + nx * 0.0080 + tx * s_off, my + ny * 0.0080 + ty * s_off, 0.0735),
                normal=(nx, ny, 0.0),
                mats=mats,
                col=col,
                scale=0.86,
            )

    # 4. Continuous Dark Recessed 360-deg Optical LiDAR / ToF Waist Slot (Z = 0.089 .. 0.123)
    optical_core = [
        octagon_profile(0.156, 0.164, 0.050, 0.089),
        octagon_profile(0.156, 0.164, 0.050, 0.125),
    ]
    add_loft("AMR_Optical_Core", optical_core, mats["optical_bench"], col, bevel=0.001)

    smoked_band = [
        octagon_profile(0.165, 0.173, 0.054, 0.091),
        octagon_profile(0.165, 0.173, 0.054, 0.122),
    ]
    add_loft("AMR_Optical_SmokedWindow", smoked_band, mats["smoked_pc"], col, bevel=0.0008, segments=1)

    tof_optics = [
        (0.0, -0.158, 0.106, (90, 0, 0)),
        (-0.052, -0.158, 0.106, (90, 0, 0)),
        (0.052, -0.158, 0.106, (90, 0, 0)),
        (0.0, 0.158, 0.106, (90, 0, 0)),
        (-0.152, 0.0, 0.106, (0, 90, 0)),
        (0.152, 0.0, 0.106, (0, 90, 0)),
    ]
    for i, (ox, oy, oz, orot) in enumerate(tof_optics):
        add_cyl(
            f"AMR_ToF_Lens_{i}",
            radius=0.009,
            depth=0.008,
            center=(ox, oy, oz),
            rot_deg=orot,
            mat=mats["lens_glass"],
            col=col,
            verts=24,
            bevel=0.0005,
        )

    add_box(
        "AMR_Front_Status_Slit",
        size=(0.026, 0.0025, 0.0020),
        center=(0.0, -0.1732, 0.106),
        mat=mats["amber_slit"],
        col=col,
        bevel=0.0003,
        segments=1,
    )

    for idx, (sx, sy) in enumerate([(-1, -1), (1, -1), (1, 1), (-1, 1)]):
        ang_z = math.degrees(math.atan2(-sx, sy))
        nx, ny = sx * 0.70710678, sy * 0.70710678
        mx = sx * (0.174 - 0.058 * 0.5)
        my = sy * (0.182 - 0.058 * 0.5)
        add_box(
            f"AMR_Optical_Stanchion_{idx}",
            size=(0.022, 0.015, 0.036),
            center=(mx + nx * 0.001, my + ny * 0.001, 0.106),
            rot_deg=(0.0, 0.0, ang_z),
            mat=mats["titanium"],
            col=col,
            bevel=0.0018,
        )

    # 5. Upper Monolithic Chamfered Armor Deck (Z = 0.122 .. 0.194)
    upper_deck_profs = [
        octagon_profile(0.184, 0.192, 0.062, 0.122),
        octagon_profile(0.188, 0.196, 0.064, 0.144),
        octagon_profile(0.168, 0.176, 0.056, 0.172),
        octagon_profile(0.136, 0.144, 0.044, 0.194),
    ]
    add_loft("AMR_Upper_Armor_Deck", upper_deck_profs, mats["petg_cf"], col, bevel=0.0024, segments=2)

    add_ring_frame(
        "AMR_Deck_PartingGroove",
        [(x, y) for (x, y, _) in octagon_profile(0.134, 0.142, 0.042, 0.0)],
        [(x, y) for (x, y, _) in octagon_profile(0.129, 0.137, 0.040, 0.0)],
        z0=0.1925,
        z1=0.1952,
        mat=mats["optical_bench"],
        col=col,
        bevel=0.0004,
        segments=1,
    )
    top_plate_profs = [
        octagon_profile(0.128, 0.136, 0.039, 0.191),
        octagon_profile(0.126, 0.134, 0.038, 0.197),
    ]
    add_loft("AMR_Top_Service_Plate", top_plate_profs, mats["petg_cf"], col, bevel=0.0012)

    add_box(
        "AMR_Front_Diag_Plate",
        size=(0.074, 0.010, 0.025),
        center=(0.0, -0.177, 0.160),
        rot_deg=(-36.0, 0.0, 0.0),
        mat=mats["gunmetal"],
        col=col,
        bevel=0.0015,
    )
    add_box(
        "AMR_Front_Datum_Tick",
        size=(0.012, 0.0025, 0.0028),
        center=(0.0, -0.1825, 0.159),
        rot_deg=(-36.0, 0.0, 0.0),
        mat=mats["signal_orange"],
        col=col,
        bevel=0.0003,
        segments=1,
    )

    for side in (-1.0, 1.0):
        for k in range(4):
            add_box(
                f"AMR_Louver_{'L' if side > 0 else 'R'}_{k}",
                size=(0.009, 0.072, 0.0038),
                center=(side * (0.178 - k * 0.006), 0.0, 0.148 + k * 0.008),
                rot_deg=(0.0, side * 34.0, 0.0),
                mat=mats["gunmetal"],
                col=col,
                bevel=0.0007,
                segments=1,
            )

    deck_bolts = [
        (-0.095, -0.115),
        (0.095, -0.115),
        (-0.112, -0.060),
        (0.112, -0.060),
        (-0.112, 0.060),
        (0.112, 0.060),
        (-0.095, 0.115),
        (0.095, 0.115),
    ]
    for idx, (bx, by) in enumerate(deck_bolts):
        add_m3_screw(f"AMR_Deck_M3_{idx:02d}", (bx, by, 0.1975), (0.0, 0.0, 1.0), mats, col, scale=0.92)

    # 6. Heavy Machined Titanium Spine Turret Flange (Z = 0.195 .. 0.224)
    add_cyl(
        "AMR_Turret_Flange",
        radius=0.098,
        depth=0.024,
        center=(0.0, 0.010, 0.207),
        mat=mats["titanium"],
        col=col,
        verts=48,
        bevel=0.0022,
    )
    add_cyl(
        "AMR_Turret_StepRing",
        radius=0.082,
        depth=0.016,
        center=(0.0, 0.010, 0.222),
        mat=mats["gunmetal"],
        col=col,
        verts=48,
        bevel=0.0018,
    )
    for k in range(8):
        ang = math.radians(k * 45.0 + 22.5)
        add_m3_screw(
            f"AMR_Turret_Bolt_{k}",
            pos=(0.088 * math.cos(ang), 0.010 + 0.088 * math.sin(ang), 0.219),
            normal=(0.0, 0.0, 1.0),
            mats=mats,
            col=col,
            scale=1.0,
        )
    add_box(
        "AMR_Turret_Datum",
        size=(0.003, 0.007, 0.007),
        center=(0.0, -0.088, 0.210),
        mat=mats["signal_orange"],
        col=col,
        bevel=0.0004,
        segments=1,
    )


# ---------------------------------------------------------------------------
# Sub-Assembly 2: Exposed Machined Twin-Rail Titanium Spine Column (Z = 0.218 .. 0.575)
# ---------------------------------------------------------------------------


def build_twin_rail_spine(mats: dict[str, bpy.types.Material], root_col: bpy.types.Collection) -> None:
    col = get_or_create_collection("02_TwinRail_Spine", root_col)

    # 1. Compact Lower Waist Torque Collar Shroud (Z = 0.224 .. 0.280)
    pedestal_profs = [
        octagon_profile(0.086, 0.072, 0.024, 0.224, y_offset=0.010),
        octagon_profile(0.078, 0.064, 0.020, 0.268, y_offset=0.010),
        octagon_profile(0.070, 0.054, 0.018, 0.284, y_offset=0.010),
    ]
    add_loft("Spine_Lower_Pedestal", pedestal_profs, mats["petg_cf"], col, bevel=0.0022)

    # 2. HERO EXPOSED Machined Twin-Rail Anodized Titanium Vertical Spine Columns (visible front & rear!)
    for side in (-1.0, 1.0):
        tag = "L" if side > 0 else "R"
        rx = side * 0.060
        # Heavy CNC machined titanium vertical box/H-section column (Z = 0.224 .. 0.600)
        add_box(
            f"Spine_TiRail_{tag}",
            size=(0.032, 0.056, 0.376),
            center=(rx, 0.010, 0.412),
            mat=mats["titanium"],
            col=col,
            bevel=0.0034,
            segments=2,
        )
        # Deep CNC dark-gunmetal lightening pockets on front, outer, and rear faces!
        for k in range(3):
            fz = 0.320 + k * 0.080
            add_box(
                f"Spine_TiRail_{tag}_FluteSide_{k}",
                size=(0.004, 0.026, 0.054),
                center=(rx + side * 0.0155, 0.010, fz),
                mat=mats["gunmetal"],
                col=col,
                bevel=0.001,
                segments=1,
            )
            add_box(
                f"Spine_TiRail_{tag}_FluteFront_{k}",
                size=(0.014, 0.004, 0.054),
                center=(rx, -0.0175, fz),
                mat=mats["gunmetal"],
                col=col,
                bevel=0.001,
                segments=1,
            )
            add_box(
                f"Spine_TiRail_{tag}_FluteRear_{k}",
                size=(0.014, 0.004, 0.054),
                center=(rx, 0.0375, fz),
                mat=mats["gunmetal"],
                col=col,
                bevel=0.001,
                segments=1,
            )
            add_m3_screw(
                f"Spine_TiRail_{tag}_BoltR_{k}",
                pos=(rx, 0.0382, fz + 0.036),
                normal=(0.0, 1.0, 0.0),
                mats=mats,
                col=col,
                scale=0.86,
            )
            add_m3_screw(
                f"Spine_TiRail_{tag}_BoltF_{k}",
                pos=(rx, -0.0182, fz + 0.036),
                normal=(0.0, -1.0, 0.0),
                mats=mats,
                col=col,
                scale=0.86,
            )

    # 3. Rigid Machined Titanium Ladder Cross-Braces spanning between twin rails
    for idx, bz in enumerate([0.300, 0.396, 0.492]):
        add_box(
            f"Spine_CrossBrace_{idx}",
            size=(0.094, 0.038, 0.020),
            center=(0.0, 0.010, bz),
            mat=mats["titanium"],
            col=col,
            bevel=0.0022,
        )
        add_box(
            f"Spine_CrossBrace_Web_{idx}",
            size=(0.050, 0.042, 0.009),
            center=(0.0, 0.010, bz),
            mat=mats["gunmetal"],
            col=col,
            bevel=0.0012,
        )

    # 4. Central Gunmetal Linear Lift / Torque Tube
    add_cyl(
        "Spine_Central_TorqueTube",
        radius=0.021,
        depth=0.355,
        center=(0.0, 0.008, 0.405),
        mat=mats["gunmetal"],
        col=col,
        verts=36,
        bevel=0.0012,
    )

    # 5. Slim Recessed Central Power Module nested cleanly BETWEEN the twin titanium rails!
    # Narrowed so the gleaming twin titanium rails remain prominently visible from ALL angles!
    cassette_profs = [
        octagon_profile(0.042, 0.036, 0.012, 0.285, y_offset=-0.018),
        octagon_profile(0.044, 0.040, 0.012, 0.320, y_offset=-0.020),
        octagon_profile(0.044, 0.040, 0.012, 0.468, y_offset=-0.020),
        octagon_profile(0.040, 0.034, 0.010, 0.505, y_offset=-0.016),
    ]
    add_loft("Spine_Power_Cassette", cassette_profs, mats["petg_cf"], col, bevel=0.002)

    for k in range(5):
        kx = -0.020 + k * 0.010
        add_box(
            f"Spine_Front_Fin_{k}",
            size=(0.0036, 0.007, 0.108),
            center=(kx, -0.058, 0.394),
            mat=mats["gunmetal"],
            col=col,
            bevel=0.0006,
            segments=1,
        )

    # 6. Rear Braided Matte-Dark Cable Carrier & Segmented Flex Drag-Chain
    for side in (-1.0, 1.0):
        pts = [
            (side * 0.018, 0.046, 0.228),
            (side * 0.020, 0.056, 0.300),
            (side * 0.020, 0.058, 0.396),
            (side * 0.020, 0.056, 0.492),
            (side * 0.024, 0.052, 0.565),
        ]
        add_tube(f"Spine_Braided_Cable_{'L' if side > 0 else 'R'}", pts, radius=0.0072, mat=mats["rubber"], col=col)

    for k in range(12):
        lz = 0.256 + k * 0.025
        add_box(
            f"Spine_DragChain_Link_{k:02d}",
            size=(0.022, 0.018, 0.018),
            center=(0.0, 0.050, lz),
            mat=mats["black_oxide"],
            col=col,
            bevel=0.0018,
            segments=1,
        )
    for idx, cz in enumerate([0.300, 0.396, 0.492]):
        add_box(
            f"Spine_CableClamp_{idx}",
            size=(0.068, 0.012, 0.015),
            center=(0.0, 0.060, cz),
            mat=mats["titanium"],
            col=col,
            bevel=0.0015,
        )
        for sx in (-0.026, 0.026):
            add_m3_screw(
                f"Spine_CableClamp_M3_{idx}_{int(sx * 1000)}",
                pos=(sx, 0.0662, cz),
                normal=(0.0, 1.0, 0.0),
                mats=mats,
                col=col,
                scale=0.78,
            )


# ---------------------------------------------------------------------------
# Sub-Assembly 3: Sculpted Faceted Athletic Upper Torso (Z = 0.512 .. 0.870)
# ---------------------------------------------------------------------------


def build_torso(mats: dict[str, bpy.types.Material], root_col: bpy.types.Collection) -> None:
    col = get_or_create_collection("03_Torso", root_col)

    # 1. Recessed Dark Sub-Chassis (produces genuine 2.5 mm crisp physical shadow parting lines!)
    subchassis = [
        trapezoid_profile(0.092, 0.088, -0.068, 0.072, 0.028, 0.024, 0.514),
        trapezoid_profile(0.132, 0.120, -0.092, 0.088, 0.036, 0.030, 0.678),
        trapezoid_profile(0.152, 0.136, -0.088, 0.086, 0.038, 0.032, 0.818),
        trapezoid_profile(0.106, 0.100, -0.068, 0.072, 0.028, 0.026, 0.864),
    ]
    add_loft("Torso_Internal_Subchassis", subchassis, mats["optical_bench"], col, bevel=0.002)

    # 2. Lower Tapered Abdominal Armor Keel (Z = 0.512 .. 0.598)
    lower_armor = [
        trapezoid_profile(0.096, 0.092, -0.074, 0.078, 0.030, 0.026, 0.512),
        trapezoid_profile(0.124, 0.114, -0.096, 0.088, 0.036, 0.028, 0.596),
    ]
    add_loft("Torso_Lower_Armor", lower_armor, mats["petg_cf"], col, bevel=0.0028)

    # 3. Mid-Chest Athletic Sculpted Faceted Armor Shell (Z = 0.600 .. 0.764)
    mid_armor = [
        trapezoid_profile(0.128, 0.118, -0.100, 0.092, 0.036, 0.030, 0.600),
        trapezoid_profile(0.148, 0.132, -0.110, 0.096, 0.042, 0.032, 0.708),
        trapezoid_profile(0.156, 0.138, -0.106, 0.094, 0.042, 0.032, 0.762),
    ]
    add_loft("Torso_Mid_Armor", mid_armor, mats["petg_cf"], col, bevel=0.0030)

    # Sculpted Left & Right Pectoral Cheek Armor Plates framing the flush 1U chest bay!
    for side in (-1.0, 1.0):
        tag = "L" if side > 0 else "R"
        add_box(
            f"Torso_PecCheek_{tag}",
            size=(0.042, 0.012, 0.112),
            center=(side * 0.086, -0.104, 0.684),
            rot_deg=(-4.0, 0.0, side * 14.0),
            mat=mats["petg_cf"],
            col=col,
            bevel=0.0032,
        )

    # 4. Upper Clavicle / Sternum Faceted Cowl (Z = 0.766 .. 0.870)
    upper_armor = [
        trapezoid_profile(0.160, 0.142, -0.106, 0.094, 0.044, 0.034, 0.766),
        trapezoid_profile(0.164, 0.144, -0.096, 0.092, 0.046, 0.036, 0.826),
        trapezoid_profile(0.114, 0.106, -0.072, 0.074, 0.032, 0.028, 0.870),
    ]
    add_loft("Torso_Upper_Cowl", upper_armor, mats["petg_cf"], col, bevel=0.0030)

    # Machined Titanium Shoulder Bulkheads & Sculpted Armored Pauldrons
    for side in (-1.0, 1.0):
        tag = "L" if side > 0 else "R"
        add_box(
            f"Torso_Shoulder_Bulkhead_{tag}",
            size=(0.018, 0.116, 0.116),
            center=(side * 0.154, -0.002, 0.774),
            mat=mats["titanium"],
            col=col,
            bevel=0.003,
        )
        pauldron = [
            octagon_profile(0.040, 0.060, 0.016, 0.818, x_offset=side * 0.164, y_offset=-0.002),
            octagon_profile(0.028, 0.048, 0.012, 0.854, x_offset=side * 0.136, y_offset=-0.002),
        ]
        add_loft(f"Torso_Shoulder_Hood_{tag}", pauldron, mats["petg_cf"], col, bevel=0.0026)
        add_box(
            f"Torso_Shoulder_TiTrim_{tag}",
            size=(0.048, 0.013, 0.007),
            center=(side * 0.148, -0.056, 0.822),
            rot_deg=(0.0, side * 14.0, 0.0),
            mat=mats["titanium"],
            col=col,
            bevel=0.0014,
        )

    # 5. Flush Modular 1U Dark Woven-Carbon Sensor Bay (recessed cleanly flush into front chest!)
    bay_outer = [(-0.058, -0.054), (0.058, -0.054), (0.058, 0.054), (-0.058, 0.054)]
    bay_inner = [(-0.051, -0.047), (0.051, -0.047), (0.051, 0.047), (-0.051, 0.047)]
    bay_mat = Matrix.Translation(Vector((0.0, -0.1078, 0.684))) @ Euler(
        (math.radians(94.5), 0.0, 0.0), "XYZ"
    ).to_matrix().to_4x4()
    add_ring_frame(
        "Torso_1U_Bay_Bezel",
        bay_outer,
        bay_inner,
        z0=-0.006,
        z1=0.0045,
        mat=mats["titanium"],
        col=col,
        bevel=0.0012,
        segments=2,
        world_matrix=bay_mat,
    )
    add_box(
        "Torso_1U_Bay_Cavity",
        size=(0.102, 0.094, 0.006),
        center=(0.0, 0.0, -0.002),
        mat=mats["optical_bench"],
        col=col,
        bevel=0.0004,
        world_matrix=bay_mat,
    )
    add_box(
        "Torso_1U_Cartridge",
        size=(0.097, 0.089, 0.0055),
        center=(0.0, 0.0, 0.0018),
        mat=mats["cf_weave"],
        col=col,
        bevel=0.0014,
        world_matrix=bay_mat,
    )
    add_box(
        "Torso_1U_OpticalBezel",
        size=(0.070, 0.021, 0.003),
        center=(0.0, 0.021, 0.0046),
        mat=mats["gunmetal"],
        col=col,
        bevel=0.0007,
        world_matrix=bay_mat,
    )
    add_box(
        "Torso_1U_OpticalGlass",
        size=(0.064, 0.015, 0.002),
        center=(0.0, 0.021, 0.0058),
        mat=mats["smoked_pc"],
        col=col,
        bevel=0.0003,
        segments=1,
        world_matrix=bay_mat,
    )
    for lx in (-0.018, 0.018):
        add_cyl(
            f"Torso_1U_Lens_{int(lx * 1000)}",
            radius=0.0055,
            depth=0.004,
            center=(lx, 0.021, 0.0042),
            mat=mats["lens_glass"],
            col=col,
            verts=24,
            bevel=0.0003,
            world_matrix=bay_mat,
        )
    for k in range(6):
        add_box(
            f"Torso_1U_Grille_{k}",
            size=(0.062, 0.0024, 0.0022),
            center=(0.0, -0.027 + k * 0.0058, 0.0049),
            mat=mats["gunmetal"],
            col=col,
            bevel=0.0004,
            segments=1,
            world_matrix=bay_mat,
        )
    for idx, (fx, fy) in enumerate([(-0.041, 0.036), (0.041, 0.036), (-0.041, -0.036), (0.041, -0.036)]):
        add_m3_screw(
            f"Torso_1U_M3_{idx}",
            pos=(fx, fy, 0.0050),
            normal=(0.0, 0.0, 1.0),
            mats=mats,
            col=col,
            scale=0.78,
            world_matrix=bay_mat,
        )
    add_box(
        "Torso_1U_LatchTab",
        size=(0.024, 0.0062, 0.0028),
        center=(0.0, -0.039, 0.0052),
        mat=mats["titanium"],
        col=col,
        bevel=0.0006,
        world_matrix=bay_mat,
    )
    add_box(
        "Torso_1U_DatumTick",
        size=(0.007, 0.002, 0.0014),
        center=(0.0, -0.039, 0.0068),
        mat=mats["signal_orange"],
        col=col,
        bevel=0.0002,
        segments=1,
        world_matrix=bay_mat,
    )

    # 6. Symmetrical Upper Clavicle Titanium Instrument Bar + Clean Upper-Left 1U Shoulder Port
    clav_mat = Matrix.Translation(Vector((0.0, -0.1015, 0.798))) @ Euler(
        (math.radians(-14.0), 0.0, 0.0), "XYZ"
    ).to_matrix().to_4x4()
    add_box(
        "Torso_Clavicle_TiBar",
        size=(0.136, 0.008, 0.019),
        center=(0.0, 0.0, 0.0),
        mat=mats["titanium"],
        col=col,
        bevel=0.0018,
        world_matrix=clav_mat,
    )
    add_box(
        "Torso_Clavicle_Slot",
        size=(0.086, 0.005, 0.0065),
        center=(0.0, -0.0038, 0.0),
        mat=mats["optical_bench"],
        col=col,
        bevel=0.0005,
        world_matrix=clav_mat,
    )
    for sx in (-0.058, 0.058):
        add_m3_screw(
            f"Torso_Clavicle_M3_{'L' if sx > 0 else 'R'}",
            pos=(sx, -0.0042, 0.0),
            normal=(0.0, -1.0, 0.0),
            mats=mats,
            col=col,
            scale=0.82,
            world_matrix=clav_mat,
        )

    aux_mat = Matrix.Translation(Vector((0.088, -0.034, 0.858))) @ Euler(
        (math.radians(16.0), math.radians(26.0), 0.0), "XYZ"
    ).to_matrix().to_4x4()
    add_box(
        "Torso_AuxBay_Bezel",
        size=(0.044, 0.040, 0.006),
        center=(0.0, 0.0, 0.0),
        mat=mats["titanium"],
        col=col,
        bevel=0.0012,
        world_matrix=aux_mat,
    )
    add_box(
        "Torso_AuxBay_Cover",
        size=(0.036, 0.032, 0.0055),
        center=(0.0, 0.0, 0.0020),
        mat=mats["cf_weave"],
        col=col,
        bevel=0.001,
        world_matrix=aux_mat,
    )

    # Outer Front Chest Stainless M3 Socket Fasteners
    chest_screws = [
        (-0.088, -0.111, 0.728),
        (0.088, -0.111, 0.728),
        (-0.088, -0.107, 0.640),
        (0.088, -0.107, 0.640),
        (-0.068, -0.089, 0.556),
        (0.068, -0.089, 0.556),
    ]
    for idx, (sx, sy, sz) in enumerate(chest_screws):
        add_m3_screw(f"Torso_Front_M3_{idx:02d}", (sx, sy, sz), (sx * 0.25, -1.0, 0.0), mats, col, scale=0.84)

    # 7. Angled 45-deg Louver Cooling Vents on Side-Chest Ribs
    for side in (-1.0, 1.0):
        tag = "L" if side > 0 else "R"
        add_box(
            f"Torso_VentRecess_{tag}",
            size=(0.012, 0.066, 0.092),
            center=(side * 0.136, -0.006, 0.662),
            rot_deg=(0.0, side * -8.0, 0.0),
            mat=mats["optical_bench"],
            col=col,
            bevel=0.0012,
        )
        for k in range(6):
            add_box(
                f"Torso_Louver_{tag}_{k}",
                size=(0.014, 0.058, 0.0038),
                center=(side * 0.140, -0.006, 0.628 + k * 0.0135),
                rot_deg=(0.0, side * 38.0, 0.0),
                mat=mats["gunmetal"],
                col=col,
                bevel=0.0006,
                segments=1,
            )

    # 8. Rear Dorsal Engineering Architecture (Grab Handle, Rear E-STOP, Thermal Fins)
    add_box(
        "Torso_Rear_HandlePocket",
        size=(0.178, 0.028, 0.068),
        center=(0.0, 0.084, 0.798),
        mat=mats["optical_bench"],
        col=col,
        bevel=0.002,
    )
    add_box(
        "Torso_Rear_GrabBar",
        size=(0.154, 0.018, 0.018),
        center=(0.0, 0.106, 0.806),
        mat=mats["titanium"],
        col=col,
        bevel=0.0038,
        segments=2,
    )
    for side in (-1.0, 1.0):
        add_box(
            f"Torso_Rear_GrabMount_{'L' if side > 0 else 'R'}",
            size=(0.020, 0.036, 0.028),
            center=(side * 0.075, 0.092, 0.806),
            mat=mats["titanium"],
            col=col,
            bevel=0.002,
        )
        add_m3_screw(
            f"Torso_Rear_GrabBolt_{'L' if side > 0 else 'R'}",
            pos=(side * 0.075, 0.1105, 0.806),
            normal=(0.0, 1.0, 0.0),
            mats=mats,
            col=col,
            scale=0.95,
        )

    # Flush Industrial Signal Orange #FF4D00 E-STOP Ring & Plunger (Rear Upper-Right Shoulder Deck)
    estop_mat = Matrix.Translation(Vector((-0.078, 0.052, 0.860))) @ Euler(
        (math.radians(-24.0), math.radians(-10.0), 0.0), "XYZ"
    ).to_matrix().to_4x4()
    add_cyl(
        "Torso_ESTOP_Shroud",
        radius=0.026,
        depth=0.016,
        center=(0.0, 0.0, 0.004),
        mat=mats["gunmetal"],
        col=col,
        verts=44,
        bevel=0.0018,
        world_matrix=estop_mat,
    )
    add_cyl(
        "Torso_ESTOP_OrangeCollar",
        radius=0.0218,
        depth=0.016,
        center=(0.0, 0.0, 0.013),
        mat=mats["signal_orange"],
        col=col,
        verts=44,
        bevel=0.0020,
        world_matrix=estop_mat,
    )
    add_cyl(
        "Torso_ESTOP_Cap",
        radius=0.0155,
        depth=0.008,
        center=(0.0, 0.0, 0.0205),
        mat=mats["petg_cf"],
        col=col,
        verts=36,
        bevel=0.0022,
        world_matrix=estop_mat,
    )
    add_cyl(
        "Torso_ESTOP_CenterDot",
        radius=0.0055,
        depth=0.002,
        center=(0.0, 0.0, 0.0242),
        mat=mats["signal_orange"],
        col=col,
        verts=24,
        bevel=0.0004,
        world_matrix=estop_mat,
    )

    # Rear Dorsal Thermal Heat-Sink Cassette & Service Bulkhead
    add_box(
        "Torso_Rear_ThermalFrame",
        size=(0.152, 0.018, 0.158),
        center=(0.0, 0.092, 0.664),
        mat=mats["gunmetal"],
        col=col,
        bevel=0.0022,
    )
    for k in range(9):
        fx = -0.056 + k * 0.014
        add_box(
            f"Torso_Rear_HeatsinkFin_{k:02d}",
            size=(0.0038, 0.014, 0.120),
            center=(fx, 0.102, 0.671),
            mat=mats["titanium"],
            col=col,
            bevel=0.0006,
            segments=1,
        )
    add_box(
        "Torso_Rear_IO_Bar",
        size=(0.126, 0.016, 0.026),
        center=(0.0, 0.095, 0.586),
        mat=mats["petg_cf"],
        col=col,
        bevel=0.0018,
    )
    for idx, px in enumerate([-0.036, -0.012, 0.012, 0.036]):
        add_cyl(
            f"Torso_Rear_PortCap_{idx}",
            radius=0.0065,
            depth=0.006,
            center=(px, 0.103, 0.586),
            rot_deg=(90.0, 0.0, 0.0),
            mat=mats["rubber"],
            col=col,
            verts=20,
            bevel=0.001,
        )
    for idx, (rx, rz) in enumerate(
        [(-0.090, 0.750), (0.090, 0.750), (-0.090, 0.638), (0.090, 0.638), (-0.072, 0.556), (0.072, 0.556)]
    ):
        add_m3_screw(f"Torso_Rear_M3_{idx:02d}", (rx, 0.097, rz), (0.0, 1.0, 0.0), mats, col, scale=0.88)


# ---------------------------------------------------------------------------
# Sub-Assembly 4: Sleek Low-Profile Monolithic Optical Sensor Pod + Titanium Gimbal
# ---------------------------------------------------------------------------


def build_head_gimbal(mats: dict[str, bpy.types.Material], root_col: bpy.types.Collection) -> None:
    col = get_or_create_collection("04_Head_OpticalPod", root_col)

    # 1. Rotary Pan Azimuth Turret Base (Z = 0.866 .. 0.898)
    add_cyl(
        "Neck_Pan_Turret",
        radius=0.042,
        depth=0.026,
        center=(0.0, 0.002, 0.880),
        mat=mats["gunmetal"],
        col=col,
        verts=48,
        bevel=0.0018,
    )
    add_cyl(
        "Neck_Pan_TiIndexRing",
        radius=0.0455,
        depth=0.007,
        center=(0.0, 0.002, 0.882),
        mat=mats["titanium"],
        col=col,
        verts=48,
        bevel=0.001,
    )
    add_box(
        "Neck_Pan_Datum",
        size=(0.0028, 0.004, 0.0065),
        center=(0.0, -0.0442, 0.882),
        mat=mats["signal_orange"],
        col=col,
        bevel=0.0003,
        segments=1,
    )

    # 2. Tight Low-Profile Machined-Titanium Twin-Fork Pan/Tilt Gimbal Yoke
    add_box(
        "Gimbal_Yoke_Crossbar",
        size=(0.216, 0.044, 0.017),
        center=(0.0, 0.002, 0.903),
        mat=mats["titanium"],
        col=col,
        bevel=0.0030,
        segments=2,
    )
    add_box(
        "Gimbal_Yoke_CrossbarCore",
        size=(0.152, 0.048, 0.0075),
        center=(0.0, 0.002, 0.903),
        mat=mats["gunmetal"],
        col=col,
        bevel=0.0012,
    )
    for side in (-1.0, 1.0):
        tag = "L" if side > 0 else "R"
        fork_profs = [
            octagon_profile(0.0105, 0.022, 0.005, 0.903, x_offset=side * 0.104, y_offset=0.002),
            octagon_profile(0.0105, 0.024, 0.005, 0.942, x_offset=side * 0.108, y_offset=0.002),
            octagon_profile(0.0095, 0.019, 0.005, 0.986, x_offset=side * 0.108, y_offset=0.002),
        ]
        add_loft(f"Gimbal_ForkArm_{tag}", fork_profs, mats["titanium"], col, bevel=0.002)

        add_cyl(
            f"Gimbal_TiltHub_{tag}",
            radius=0.019,
            depth=0.013,
            center=(side * 0.115, 0.002, 0.968),
            rot_deg=(0.0, 90.0, 0.0),
            mat=mats["gunmetal"],
            col=col,
            verts=36,
            bevel=0.0016,
        )
        add_cyl(
            f"Gimbal_TiltCap_{tag}",
            radius=0.0125,
            depth=0.007,
            center=(side * 0.121, 0.002, 0.968),
            rot_deg=(0.0, 90.0, 0.0),
            mat=mats["titanium"],
            col=col,
            verts=32,
            bevel=0.0012,
        )
        add_cyl(
            f"Gimbal_Trunnion_{tag}",
            radius=0.013,
            depth=0.022,
            center=(side * 0.096, 0.002, 0.968),
            rot_deg=(0.0, 90.0, 0.0),
            mat=mats["titanium"],
            col=col,
            verts=32,
            bevel=0.001,
        )
        for b in range(4):
            ang = math.radians(b * 90.0 + 45.0)
            add_m3_screw(
                f"Gimbal_TiltBolt_{tag}_{b}",
                pos=(side * 0.1225, 0.002 + 0.015 * math.cos(ang), 0.968 + 0.015 * math.sin(ang)),
                normal=(side, 0.0, 0.0),
                mats=mats,
                col=col,
                scale=0.64,
            )

    # 3. Ultra-Sleek Wide Low-Profile Faceted Trapezoidal Optical Sensor Pod (194 x 82 x 150 mm!)
    # Panoramic 2.35:1 surveyor silhouette with sharp 45-deg cantilevered brow hood — ZERO egg / ZERO toaster!
    head_mat = Matrix.Translation(Vector((0.0, 0.002, 0.968))) @ Euler(
        (math.radians(-4.5), 0.0, 0.0), "XYZ"
    ).to_matrix().to_4x4()

    pod_profs = [
        trapezoid_profile(0.080, 0.070, -0.056, 0.066, 0.018, 0.018, -0.036),  # Sleek beveled chin
        trapezoid_profile(0.097, 0.084, -0.068, 0.076, 0.020, 0.020, -0.020),  # Lower visor cheek
        trapezoid_profile(0.098, 0.085, -0.070, 0.078, 0.020, 0.020, +0.018),  # Upper visor cheek
        trapezoid_profile(0.095, 0.081, -0.090, 0.072, 0.022, 0.020, +0.034),  # Aggressive 45-deg brow overhang!
        trapezoid_profile(0.076, 0.066, -0.068, 0.058, 0.018, 0.018, +0.046),  # Flat-chamfered stealth crown
    ]
    add_loft("Head_Monolithic_Chassis", pod_profs, mats["petg_cf"], col, bevel=0.0022, world_matrix=head_mat)

    # Flush top service seam + low-profile stealth IMU plate (keeps head low and wide!)
    add_loft(
        "Head_Top_PartingSeam",
        [
            trapezoid_profile(0.074, 0.064, -0.064, 0.055, 0.016, 0.016, 0.0445),
            trapezoid_profile(0.074, 0.064, -0.064, 0.055, 0.016, 0.016, 0.0480),
        ],
        mats["optical_bench"],
        col,
        bevel=0.0005,
        segments=1,
        world_matrix=head_mat,
    )
    add_loft(
        "Head_Top_ArmorCap",
        [
            trapezoid_profile(0.072, 0.062, -0.062, 0.053, 0.015, 0.015, 0.0475),
            trapezoid_profile(0.062, 0.054, -0.052, 0.045, 0.014, 0.014, 0.0555),
        ],
        mats["petg_cf"],
        col,
        bevel=0.0018,
        world_matrix=head_mat,
    )
    for idx, (hx, hy) in enumerate([(-0.046, -0.036), (0.046, -0.036), (-0.040, 0.034), (0.040, 0.034)]):
        add_m3_screw(
            f"Head_TopCap_M3_{idx}",
            pos=(hx, hy, 0.0558),
            normal=(0.0, 0.0, 1.0),
            mats=mats,
            col=col,
            scale=0.68,
            world_matrix=head_mat,
        )

    for side in (-1.0, 1.0):
        add_box(
            f"Head_SidePlate_{'L' if side > 0 else 'R'}",
            size=(0.006, 0.084, 0.028),
            center=(side * 0.095, 0.004, 0.0),
            mat=mats["gunmetal"],
            col=col,
            bevel=0.0014,
            world_matrix=head_mat,
        )
        add_m3_screw(
            f"Head_Side_M3_{'L' if side > 0 else 'R'}_F",
            pos=(side * 0.0985, -0.028, 0.0),
            normal=(side, 0.0, 0.0),
            mats=mats,
            col=col,
            scale=0.66,
            world_matrix=head_mat,
        )
        add_m3_screw(
            f"Head_Side_M3_{'L' if side > 0 else 'R'}_R",
            pos=(side * 0.0985, 0.034, 0.0),
            normal=(side, 0.0, 0.0),
            mats=mats,
            col=col,
            scale=0.66,
            world_matrix=head_mat,
        )

    for k in range(4):
        add_box(
            f"Head_Rear_Louver_{k}",
            size=(0.090, 0.006, 0.0034),
            center=(0.0, 0.077, -0.014 + k * 0.009),
            rot_deg=(-25.0, 0.0, 0.0),
            mat=mats["gunmetal"],
            col=col,
            bevel=0.0005,
            segments=1,
            world_matrix=head_mat,
        )

    # 4. Recessed Flush Dark Smoked Polycarbonate Optical Visor Bar (164 x 38 mm)
    # Cleanly vertical under the 45-deg cantilevered brow hood; internal optics & amber slit read through smoked glass!
    visor_mat = head_mat @ Matrix.Translation(Vector((0.0, -0.0685, 0.0))) @ Euler(
        (math.radians(94.0), 0.0, 0.0), "XYZ"
    ).to_matrix().to_4x4()
    v_outer = [(-0.084, -0.020), (0.084, -0.020), (0.087, 0.020), (-0.087, 0.020)]
    v_inner = [(-0.077, -0.015), (0.077, -0.015), (0.079, 0.015), (-0.079, 0.015)]
    add_ring_frame(
        "Head_Visor_Bezel",
        v_outer,
        v_inner,
        z0=-0.014,
        z1=0.007,
        mat=mats["gunmetal"],
        col=col,
        bevel=0.0014,
        segments=2,
        world_matrix=visor_mat,
    )
    add_box(
        "Head_Optical_Bench",
        size=(0.156, 0.030, 0.010),
        center=(0.0, 0.0, -0.015),
        mat=mats["optical_bench"],
        col=col,
        bevel=0.0008,
        world_matrix=visor_mat,
    )

    # Dual Stereo Precision Camera Optics behind smoked polycarbonate (ZERO cartoon eyes!)
    for side in (-1.0, 1.0):
        tag = "L" if side > 0 else "R"
        lx = side * 0.045
        add_cyl(
            f"Head_StereoBarrel_{tag}",
            radius=0.0128,
            depth=0.014,
            center=(lx, 0.001, -0.006),
            mat=mats["gunmetal"],
            col=col,
            verts=40,
            bevel=0.0010,
            world_matrix=visor_mat,
        )
        # Subtle fine titanium aperture ring catching a Leica optical micro-glint behind smoked glass
        add_cyl(
            f"Head_StereoRing_{tag}",
            radius=0.0110,
            depth=0.0025,
            center=(lx, 0.001, +0.0006),
            mat=mats["titanium"],
            col=col,
            verts=40,
            bevel=0.0004,
            world_matrix=visor_mat,
        )
        add_cyl(
            f"Head_StereoGlass_{tag}",
            radius=0.0092,
            depth=0.004,
            center=(lx, 0.001, -0.0008),
            mat=mats["lens_glass"],
            col=col,
            verts=36,
            bevel=0.0008,
            world_matrix=visor_mat,
        )

    # Central Solid-State Depth / ToF Sensor Module
    add_box(
        "Head_Center_ToF_Housing",
        size=(0.028, 0.014, 0.010),
        center=(0.0, 0.002, -0.0075),
        mat=mats["gunmetal"],
        col=col,
        bevel=0.0008,
        world_matrix=visor_mat,
    )
    add_box(
        "Head_Center_ToF_Optic",
        size=(0.021, 0.009, 0.003),
        center=(0.0, 0.002, -0.0012),
        mat=mats["lens_glass"],
        col=col,
        bevel=0.0003,
        segments=1,
        world_matrix=visor_mat,
    )

    # Ultra-thin recessed precision optical amber/orange hairline status slit (lower visor edge — ZERO eyes!)
    add_box(
        "Head_Status_HairlineSlit",
        size=(0.046, 0.0016, 0.0026),
        center=(0.0, -0.0124, +0.0005),
        mat=mats["amber_slit"],
        col=col,
        bevel=0.0003,
        segments=1,
        world_matrix=visor_mat,
    )

    # Flush Dark Smoked Polycarbonate Optical Visor Pane
    add_box(
        "Head_Visor_SmokedPane",
        size=(0.156, 0.0295, 0.0026),
        center=(0.0, 0.0, 0.0045),
        mat=mats["smoked_pc"],
        col=col,
        bevel=0.0005,
        segments=1,
        world_matrix=visor_mat,
    )


# ---------------------------------------------------------------------------
# Sub-Assembly 5: Dual 5/6-DOF Industrial Manipulator Arms & Quick-Change Wrists
# ---------------------------------------------------------------------------


def _build_arm_link_with_relief(
    name: str,
    length: float,
    w0: float,
    d0: float,
    w1: float,
    d1: float,
    mats: dict[str, bpy.types.Material],
    col: bpy.types.Collection,
    world_matrix: Matrix,
) -> None:
    """Build a muscular chamfered PETG-CF structural arm link with recessed CNC truss relief channels."""
    add_box(
        f"{name}_TiCoreWeb",
        size=(w0 * 0.72, d0 * 0.56, length - 0.016),
        center=(0.0, 0.0, -length * 0.5),
        mat=mats["titanium"],
        col=col,
        bevel=0.002,
        world_matrix=world_matrix,
    )
    link_profs = [
        octagon_profile(w0 * 0.5, d0 * 0.5, min(w0, d0) * 0.24, -0.006),
        octagon_profile(w0 * 0.54, d0 * 0.54, min(w0, d0) * 0.24, -length * 0.22),
        octagon_profile(w1 * 0.54, d1 * 0.54, min(w1, d1) * 0.24, -length * 0.78),
        octagon_profile(w1 * 0.5, d1 * 0.5, min(w1, d1) * 0.24, -length + 0.006),
    ]
    add_loft(f"{name}_CarbonShell", link_profs, mats["petg_cf"], col, bevel=0.0024, world_matrix=world_matrix)

    w_mid = 0.5 * (w0 + w1)
    d_mid = 0.5 * (d0 + d1)
    for side in (-1.0, 1.0):
        tag = "L" if side > 0 else "R"
        px = side * (w_mid * 0.525)
        add_box(
            f"{name}_ReliefBezel_{tag}",
            size=(0.0032, d_mid * 0.54, length * 0.56),
            center=(px, 0.0, -length * 0.50),
            mat=mats["gunmetal"],
            col=col,
            bevel=0.0009,
            world_matrix=world_matrix,
        )
        for idx, (pz, rot_x) in enumerate([(-length * 0.36, 0.0), (-length * 0.64, 180.0)]):
            pm = (
                world_matrix
                @ Matrix.Translation(Vector((px + side * 0.0012, 0.0, pz)))
                @ Euler((math.radians(rot_x), 0.0, 0.0), "XYZ").to_matrix().to_4x4()
            )
            bm = bmesh.new()
            tri_pts = [
                (0.0, -d_mid * 0.20, length * 0.095),
                (0.0, +d_mid * 0.20, length * 0.095),
                (0.0, 0.0, -length * 0.095),
            ]
            v0 = [bm.verts.new(Vector((x - side * 0.001, y, z))) for (x, y, z) in tri_pts]
            v1 = [bm.verts.new(Vector((x + side * 0.0012, y, z))) for (x, y, z) in tri_pts]
            bm.faces.new(v0)
            bm.faces.new(list(reversed(v1)))
            for i in range(3):
                j = (i + 1) % 3
                bm.faces.new((v0[i], v0[j], v1[j], v1[i]))
            bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
            finalize_mesh(
                f"{name}_TriRecess_{tag}_{idx}",
                bm,
                mats["optical_bench"],
                col,
                smooth=False,
                weighted_normal=False,
                matrix=pm,
            )
        add_box(
            f"{name}_TiTrussBar_{tag}",
            size=(0.0028, d_mid * 0.44, 0.006),
            center=(px + side * 0.0015, 0.0, -length * 0.50),
            rot_deg=(28.0, 0.0, 0.0),
            mat=mats["titanium"],
            col=col,
            bevel=0.0006,
            world_matrix=world_matrix,
        )
        for kz in (-length * 0.14, -length * 0.86):
            add_m3_screw(
                f"{name}_M3_{tag}_{int(-kz * 1000)}",
                pos=(side * (w0 * 0.525 if kz > -length * 0.5 else w1 * 0.525), 0.0, kz),
                normal=(side, 0.0, 0.0),
                mats=mats,
                col=col,
                scale=0.76,
                world_matrix=world_matrix,
            )

    cable_pts = [
        (0.0, d0 * 0.52, -0.015),
        (0.0, d0 * 0.56, -length * 0.33),
        (0.0, d1 * 0.56, -length * 0.67),
        (0.0, d1 * 0.52, -length + 0.015),
    ]
    add_tube(f"{name}_Cable", cable_pts, radius=0.0048, mat=mats["rubber"], col=col, world_matrix=world_matrix)
    add_box(
        f"{name}_CableClip",
        size=(0.016, 0.008, 0.010),
        center=(0.0, d0 * 0.56, -length * 0.50),
        mat=mats["titanium"],
        col=col,
        bevel=0.001,
        world_matrix=world_matrix,
    )


def _build_quick_change_wrist(
    name: str,
    side: float,
    mats: dict[str, bpy.types.Material],
    col: bpy.types.Collection,
    wrist_mat: Matrix,
) -> Matrix:
    """Build the unified Track 1 tool-free quick-change wrist dock with Signal Orange #FF4D00 release trigger."""
    add_cyl(
        f"{name}_RollActuator",
        radius=0.026,
        depth=0.026,
        center=(0.0, 0.0, -0.013),
        mat=mats["gunmetal"],
        col=col,
        verts=40,
        bevel=0.0016,
        world_matrix=wrist_mat,
    )
    add_cyl(
        f"{name}_ZeroIndexRing",
        radius=0.0275,
        depth=0.005,
        center=(0.0, 0.0, -0.013),
        mat=mats["titanium"],
        col=col,
        verts=40,
        bevel=0.0008,
        world_matrix=wrist_mat,
    )
    add_box(
        f"{name}_RollDatum",
        size=(0.0026, 0.004, 0.0055),
        center=(0.0, -0.0268, -0.013),
        mat=mats["signal_orange"],
        col=col,
        bevel=0.0003,
        segments=1,
        world_matrix=wrist_mat,
    )

    dock_profs = [
        octagon_profile(0.030, 0.029, 0.009, -0.026),
        octagon_profile(0.032, 0.031, 0.010, -0.042),
        octagon_profile(0.031, 0.030, 0.009, -0.056),
    ]
    add_loft(f"{name}_DockHousing", dock_profs, mats["petg_cf"], col, bevel=0.0018, world_matrix=wrist_mat)

    for gx in (-0.019, 0.019):
        add_box(
            f"{name}_DovetailRail_{'L' if gx > 0 else 'R'}",
            size=(0.008, 0.048, 0.012),
            center=(gx, 0.0, -0.056),
            mat=mats["titanium"],
            col=col,
            bevel=0.0012,
            world_matrix=wrist_mat,
        )

    # Signature Signal Orange #FF4D00 (RAL 2009) Tool-Free Quick-Change Release Trigger Collar
    orange_collar_outer = [(x, y) for (x, y, _) in octagon_profile(0.0352, 0.0342, 0.011, 0.0)]
    orange_collar_inner = [(x, y) for (x, y, _) in octagon_profile(0.0295, 0.0285, 0.009, 0.0)]
    add_ring_frame(
        f"{name}_OrangeLatchRing",
        orange_collar_outer,
        orange_collar_inner,
        z0=-0.049,
        z1=-0.035,
        mat=mats["signal_orange"],
        col=col,
        bevel=0.0016,
        segments=2,
        world_matrix=wrist_mat,
    )
    add_box(
        f"{name}_OrangeTriggerPaddle",
        size=(0.015, 0.026, 0.021),
        center=(side * 0.034, -0.006, -0.042),
        rot_deg=(0.0, side * -12.0, 0.0),
        mat=mats["signal_orange"],
        col=col,
        bevel=0.0022,
        world_matrix=wrist_mat,
    )
    for k in range(4):
        add_box(
            f"{name}_TriggerRib_{k}",
            size=(0.003, 0.020, 0.0022),
            center=(side * 0.041, -0.006, -0.0475 + k * 0.0038),
            mat=mats["signal_orange"],
            col=col,
            bevel=0.0004,
            segments=1,
            world_matrix=wrist_mat,
        )

    for sy in (-0.016, 0.016):
        add_m3_screw(
            f"{name}_DockPin_{int(sy * 1000)}",
            pos=(-side * 0.032, sy, -0.042),
            normal=(-side, 0.0, 0.0),
            mats=mats,
            col=col,
            scale=0.72,
            world_matrix=wrist_mat,
        )

    return wrist_mat @ Matrix.Translation(Vector((0.0, 0.0, -0.060)))


def _build_gen2_organ_claw(
    name: str,
    mats: dict[str, bpy.types.Material],
    col: bpy.types.Collection,
    tool_mat: Matrix,
) -> None:
    """Build the faceted micro-ridged Gen 2 industrial organ claw (unified with Track 1 organ-compiler)."""
    root_profs = [
        octagon_profile(0.025, 0.025, 0.006, 0.002),
        octagon_profile(0.029, 0.025, 0.007, -0.014),
    ]
    add_loft(f"{name}_DovetailRoot", root_profs, mats["gunmetal"], col, bevel=0.0014, world_matrix=tool_mat)

    palm_profs = [
        octagon_profile(0.038, 0.023, 0.008, -0.014),
        octagon_profile(0.048, 0.025, 0.010, -0.034),
        octagon_profile(0.044, 0.021, 0.008, -0.046),
    ]
    add_loft(f"{name}_PalmYoke", palm_profs, mats["petg_cf"], col, bevel=0.002, world_matrix=tool_mat)

    add_box(
        f"{name}_PalmTiBridge",
        size=(0.068, 0.027, 0.012),
        center=(0.0, 0.0, -0.026),
        mat=mats["titanium"],
        col=col,
        bevel=0.0016,
        world_matrix=tool_mat,
    )
    for sx in (-0.025, 0.025):
        add_m3_screw(
            f"{name}_PalmBolt_{'L' if sx > 0 else 'R'}",
            pos=(sx, -0.014, -0.026),
            normal=(0.0, -1.0, 0.0),
            mats=mats,
            col=col,
            scale=0.78,
            world_matrix=tool_mat,
        )

    cz = -0.094
    r_inner = 0.036
    r_outer = 0.047
    jaw_thick = 0.025

    for side in (-1.0, 1.0):
        tag = "L" if side > 0 else "R"
        n_seg = 9
        bm = bmesh.new()
        rings: list[list[bmesh.types.BMVert]] = []
        for i in range(n_seg + 1):
            t = i / n_seg
            ang = math.radians(24.0 + t * 102.0)
            ri = r_inner
            ro = r_outer + (1.0 - t) * 0.005 - t * 0.002
            half_y = (jaw_thick * 0.5) * (1.0 - 0.14 * t)
            c_ang = math.cos(ang)
            s_ang = math.sin(ang)
            xi, zi = side * ri * s_ang, cz + ri * c_ang
            xo, zo = side * ro * s_ang, cz + ro * c_ang
            ch = 0.0028
            ring = [
                bm.verts.new(Vector((xi, -half_y + ch, zi))),
                bm.verts.new(Vector((xo, -half_y, zo))),
                bm.verts.new(Vector((xo, +half_y, zo))),
                bm.verts.new(Vector((xi, +half_y - ch, zi))),
            ]
            rings.append(ring)

        for i in range(n_seg):
            r0, r1 = rings[i], rings[i + 1]
            for k in range(4):
                kn = (k + 1) % 4
                bm.faces.new((r0[k], r0[kn], r1[kn], r1[k]))
        bm.faces.new(list(reversed(rings[0])))
        bm.faces.new(rings[-1])
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
        bmesh.ops.bevel(bm, geom=bm.edges[:], offset=0.0014, segments=2, affect="EDGES", clamp_overlap=True)
        finalize_mesh(f"{name}_Jaw_{tag}", bm, mats["petg_cf"], col, smooth=True, weighted_normal=True, matrix=tool_mat)

        for k in range(4):
            t = 0.12 + k * 0.22
            ang = math.radians(24.0 + t * 102.0)
            ro_rib = r_outer + 0.0045 - t * 0.002
            rx = side * ro_rib * math.sin(ang)
            rz = cz + ro_rib * math.cos(ang)
            add_box(
                f"{name}_JawRib_{tag}_{k}",
                size=(0.007, 0.008, 0.015),
                center=(rx, 0.0, rz),
                rot_deg=(0.0, side * math.degrees(ang), 0.0),
                mat=mats["gunmetal"],
                col=col,
                bevel=0.0012,
                world_matrix=tool_mat,
            )

        for k in range(9):
            t = 0.12 + k * 0.098
            ang = math.radians(24.0 + t * 102.0)
            r_tooth = r_inner - 0.0010
            tx = side * r_tooth * math.sin(ang)
            tz = cz + r_tooth * math.cos(ang)
            add_box(
                f"{name}_Ridge_{tag}_{k:02d}",
                size=(0.0038, 0.019, 0.0034),
                center=(tx, 0.0, tz),
                rot_deg=(0.0, side * (math.degrees(ang) + 28.0), 0.0),
                mat=mats["titanium"],
                col=col,
                bevel=0.0005,
                segments=1,
                world_matrix=tool_mat,
            )


def _build_parallel_manipulator(
    name: str,
    mats: dict[str, bpy.types.Material],
    col: bpy.types.Collection,
    tool_mat: Matrix,
) -> None:
    """Build Style A precision dual-finger parallel manipulator for the left quick-change wrist."""
    root_profs = [
        octagon_profile(0.025, 0.025, 0.006, 0.002),
        octagon_profile(0.029, 0.025, 0.007, -0.014),
    ]
    add_loft(f"{name}_DovetailRoot", root_profs, mats["gunmetal"], col, bevel=0.0014, world_matrix=tool_mat)

    add_box(
        f"{name}_ActuatorBody",
        size=(0.076, 0.038, 0.032),
        center=(0.0, 0.0, -0.030),
        mat=mats["petg_cf"],
        col=col,
        bevel=0.0024,
        world_matrix=tool_mat,
    )
    for ry in (-0.011, 0.011):
        add_cyl(
            f"{name}_GuideRod_{'F' if ry < 0 else 'R'}",
            radius=0.0033,
            depth=0.070,
            center=(0.0, ry, -0.044),
            rot_deg=(0.0, 90.0, 0.0),
            mat=mats["stainless"],
            col=col,
            verts=20,
            bevel=0.0004,
            world_matrix=tool_mat,
        )
    add_box(
        f"{name}_CenterCap",
        size=(0.022, 0.040, 0.020),
        center=(0.0, 0.0, -0.030),
        mat=mats["titanium"],
        col=col,
        bevel=0.0015,
        world_matrix=tool_mat,
    )
    add_m3_screw(
        f"{name}_CenterBolt",
        pos=(0.0, -0.0205, -0.030),
        normal=(0.0, -1.0, 0.0),
        mats=mats,
        col=col,
        scale=0.72,
        world_matrix=tool_mat,
    )

    for side in (-1.0, 1.0):
        tag = "L" if side > 0 else "R"
        fx = side * 0.024
        add_box(
            f"{name}_Carriage_{tag}",
            size=(0.016, 0.028, 0.018),
            center=(fx, 0.0, -0.049),
            mat=mats["titanium"],
            col=col,
            bevel=0.0016,
            world_matrix=tool_mat,
        )
        finger_profs = [
            octagon_profile(0.0075, 0.012, 0.0025, -0.056, x_offset=fx),
            octagon_profile(0.0068, 0.011, 0.0022, -0.088, x_offset=fx * 0.92),
            octagon_profile(0.0055, 0.009, 0.0020, -0.118, x_offset=fx * 0.78),
        ]
        add_loft(f"{name}_Finger_{tag}", finger_profs, mats["petg_cf"], col, bevel=0.0014, world_matrix=tool_mat)
        add_box(
            f"{name}_GripPad_{tag}",
            size=(0.0045, 0.016, 0.036),
            center=(fx * 0.78 - side * 0.0048, 0.0, -0.098),
            mat=mats["rubber"],
            col=col,
            bevel=0.0008,
            world_matrix=tool_mat,
        )
        for g in range(5):
            add_box(
                f"{name}_PadRib_{tag}_{g}",
                size=(0.0018, 0.014, 0.0022),
                center=(fx * 0.78 - side * 0.0072, 0.0, -0.111 + g * 0.0065),
                mat=mats["rubber"],
                col=col,
                bevel=0.0003,
                segments=1,
                world_matrix=tool_mat,
            )
        add_m3_screw(
            f"{name}_FingerBolt_{tag}",
            pos=(fx * 0.96 + side * 0.0072, 0.0, -0.072),
            normal=(side, 0.0, 0.0),
            mats=mats,
            col=col,
            scale=0.68,
            world_matrix=tool_mat,
        )


def build_arm(
    side: float,
    mats: dict[str, bpy.types.Material],
    root_col: bpy.types.Collection,
    *,
    shoulder_pitch_deg: float,
    shoulder_splay_deg: float,
    elbow_pitch_deg: float,
    wrist_pitch_deg: float,
    wrist_roll_deg: float,
    tool_kind: str,
) -> Vector:
    """Build one complete 5/6-DOF industrial manipulator arm with exact FK; returns wrist dock world position."""
    tag = "Left" if side > 0 else "Right"
    col = get_or_create_collection(f"05_Arm_{tag}", root_col)

    j1_mat = Matrix.Translation(Vector((side * 0.174, -0.002, 0.774)))
    add_cyl(
        f"Arm_{tag}_J1_Drum",
        radius=0.045,
        depth=0.048,
        center=(side * 0.008, 0.0, 0.0),
        rot_deg=(0.0, 90.0, 0.0),
        mat=mats["gunmetal"],
        col=col,
        verts=48,
        bevel=0.0022,
        world_matrix=j1_mat,
    )
    add_cyl(
        f"Arm_{tag}_J1_TiCap",
        radius=0.037,
        depth=0.010,
        center=(side * 0.033, 0.0, 0.0),
        rot_deg=(0.0, 90.0, 0.0),
        mat=mats["titanium"],
        col=col,
        verts=44,
        bevel=0.0018,
        world_matrix=j1_mat,
    )
    add_cyl(
        f"Arm_{tag}_J1_IndexRing",
        radius=0.0465,
        depth=0.005,
        center=(side * 0.020, 0.0, 0.0),
        rot_deg=(0.0, 90.0, 0.0),
        mat=mats["titanium"],
        col=col,
        verts=48,
        bevel=0.0008,
        world_matrix=j1_mat,
    )
    add_box(
        f"Arm_{tag}_J1_Datum",
        size=(0.005, 0.004, 0.008),
        center=(side * 0.020, -0.0462, 0.0),
        mat=mats["signal_orange"],
        col=col,
        bevel=0.0003,
        segments=1,
        world_matrix=j1_mat,
    )
    for k in range(6):
        ang = math.radians(k * 60.0)
        add_m3_screw(
            f"Arm_{tag}_J1_Bolt_{k}",
            pos=(side * 0.0382, 0.0275 * math.cos(ang), 0.0275 * math.sin(ang)),
            normal=(side, 0.0, 0.0),
            mats=mats,
            col=col,
            scale=0.76,
            world_matrix=j1_mat,
        )

    j2_mat = (
        j1_mat
        @ Matrix.Translation(Vector((side * 0.036, 0.0, 0.0)))
        @ Euler((math.radians(-shoulder_pitch_deg), math.radians(side * -shoulder_splay_deg), 0.0), "XYZ")
        .to_matrix()
        .to_4x4()
    )

    add_box(
        f"Arm_{tag}_J2_Yoke",
        size=(0.034, 0.058, 0.054),
        center=(side * 0.010, 0.0, -0.022),
        mat=mats["titanium"],
        col=col,
        bevel=0.0026,
        world_matrix=j2_mat,
    )
    add_cyl(
        f"Arm_{tag}_J2_Drum",
        radius=0.034,
        depth=0.046,
        center=(side * 0.012, 0.0, -0.044),
        rot_deg=(90.0, 0.0, 0.0),
        mat=mats["gunmetal"],
        col=col,
        verts=40,
        bevel=0.0018,
        world_matrix=j2_mat,
    )
    add_cyl(
        f"Arm_{tag}_J2_CapF",
        radius=0.023,
        depth=0.006,
        center=(side * 0.012, -0.024, -0.044),
        rot_deg=(90.0, 0.0, 0.0),
        mat=mats["titanium"],
        col=col,
        verts=32,
        bevel=0.001,
        world_matrix=j2_mat,
    )

    upper_len = 0.200
    upper_mat = j2_mat @ Matrix.Translation(Vector((side * 0.012, 0.0, -0.058)))
    _build_arm_link_with_relief(
        f"Arm_{tag}_Upper",
        length=upper_len,
        w0=0.056,
        d0=0.058,
        w1=0.048,
        d1=0.050,
        mats=mats,
        col=col,
        world_matrix=upper_mat,
    )

    j3_mat = upper_mat @ Matrix.Translation(Vector((0.0, 0.0, -upper_len - 0.012)))
    add_cyl(
        f"Arm_{tag}_J3_Drum",
        radius=0.035,
        depth=0.052,
        center=(0.0, 0.0, 0.0),
        rot_deg=(0.0, 90.0, 0.0),
        mat=mats["gunmetal"],
        col=col,
        verts=44,
        bevel=0.002,
        world_matrix=j3_mat,
    )
    for eside in (-1.0, 1.0):
        add_cyl(
            f"Arm_{tag}_J3_TiCap_{'L' if eside > 0 else 'R'}",
            radius=0.027,
            depth=0.006,
            center=(eside * 0.027, 0.0, 0.0),
            rot_deg=(0.0, 90.0, 0.0),
            mat=mats["titanium"],
            col=col,
            verts=36,
            bevel=0.0012,
            world_matrix=j3_mat,
        )
        for b in range(4):
            ang = math.radians(b * 90.0 + 45.0)
            add_m3_screw(
                f"Arm_{tag}_J3_Bolt_{'L' if eside > 0 else 'R'}_{b}",
                pos=(eside * 0.0302, 0.019 * math.cos(ang), 0.019 * math.sin(ang)),
                normal=(eside, 0.0, 0.0),
                mats=mats,
                col=col,
                scale=0.68,
                world_matrix=j3_mat,
            )
    add_box(
        f"Arm_{tag}_J3_Datum",
        size=(0.005, 0.004, 0.007),
        center=(side * 0.023, -0.0352, 0.0),
        mat=mats["signal_orange"],
        col=col,
        bevel=0.0003,
        segments=1,
        world_matrix=j3_mat,
    )

    fore_len = 0.184
    fore_mat = (
        j3_mat
        @ Euler((math.radians(-elbow_pitch_deg), 0.0, 0.0), "XYZ").to_matrix().to_4x4()
        @ Matrix.Translation(Vector((0.0, 0.0, -0.018)))
    )
    _build_arm_link_with_relief(
        f"Arm_{tag}_Forearm",
        length=fore_len,
        w0=0.050,
        d0=0.052,
        w1=0.043,
        d1=0.043,
        mats=mats,
        col=col,
        world_matrix=fore_mat,
    )

    j4_mat = fore_mat @ Matrix.Translation(Vector((0.0, 0.0, -fore_len - 0.010)))
    add_cyl(
        f"Arm_{tag}_J4_Drum",
        radius=0.026,
        depth=0.044,
        center=(0.0, 0.0, 0.0),
        rot_deg=(0.0, 90.0, 0.0),
        mat=mats["gunmetal"],
        col=col,
        verts=36,
        bevel=0.0016,
        world_matrix=j4_mat,
    )
    for eside in (-1.0, 1.0):
        add_cyl(
            f"Arm_{tag}_J4_TiCap_{'L' if eside > 0 else 'R'}",
            radius=0.018,
            depth=0.005,
            center=(eside * 0.023, 0.0, 0.0),
            rot_deg=(0.0, 90.0, 0.0),
            mat=mats["titanium"],
            col=col,
            verts=28,
            bevel=0.001,
            world_matrix=j4_mat,
        )

    wrist_mat = (
        j4_mat
        @ Euler((math.radians(-wrist_pitch_deg), 0.0, math.radians(wrist_roll_deg)), "XYZ").to_matrix().to_4x4()
        @ Matrix.Translation(Vector((0.0, 0.0, -0.016)))
    )
    tool_mat = _build_quick_change_wrist(f"Arm_{tag}_Wrist", side, mats, col, wrist_mat)

    if tool_kind == "gen2_claw":
        _build_gen2_organ_claw(f"Arm_{tag}_Gen2Claw", mats, col, tool_mat)
    else:
        _build_parallel_manipulator(f"Arm_{tag}_ParallelGripper", mats, col, tool_mat)

    return (wrist_mat @ Vector((0.0, 0.0, -0.042)))


# ---------------------------------------------------------------------------
# Dark Obsidian Seamless Studio Sweep & Physically Calibrated Leica/DJI Lighting
# ---------------------------------------------------------------------------


def build_studio(mats: dict[str, bpy.types.Material], root_col: bpy.types.Collection) -> dict[str, bpy.types.Object]:
    col = get_or_create_collection("00_Studio", root_col)

    bm = bmesh.new()
    n_rad = 64
    rings_def = [
        (0.0, 0.0),
        (1.0, 0.0),
        (2.0, 0.0),
        (3.0, 0.0),
        (3.6, 0.05),
        (4.3, 0.22),
        (5.0, 0.56),
        (5.8, 1.15),
        (6.5, 2.00),
        (7.2, 3.15),
        (8.0, 4.60),
    ]
    center_v = bm.verts.new(Vector((0.0, 0.0, 0.0)))
    ring_verts: list[list[bmesh.types.BMVert]] = []
    for rad, rz in rings_def[1:]:
        rv = []
        for i in range(n_rad):
            ang = 2.0 * math.pi * i / n_rad
            rv.append(bm.verts.new(Vector((rad * math.cos(ang), rad * math.sin(ang), rz))))
        ring_verts.append(rv)

    for i in range(n_rad):
        j = (i + 1) % n_rad
        bm.faces.new((center_v, ring_verts[0][i], ring_verts[0][j]))
    for r_idx in range(len(ring_verts) - 1):
        r0, r1 = ring_verts[r_idx], ring_verts[r_idx + 1]
        for i in range(n_rad):
            j = (i + 1) % n_rad
            bm.faces.new((r0[i], r1[i], r1[j], r0[j]))

    finalize_mesh("Studio_Obsidian_Sweep", bm, mats["studio"], col, smooth=True, weighted_normal=False)

    rig = bpy.data.objects.new("Studio_LightRig_Pivot", None)
    col.objects.link(rig)

    def add_area_light(
        name: str,
        location: tuple[float, float, float],
        target: tuple[float, float, float],
        energy: float,
        color: tuple[float, float, float],
        size_x: float,
        size_y: float,
        spread_deg: float = 95.0,
    ) -> bpy.types.Object:
        ldata = bpy.data.lights.new(name=name, type="AREA")
        ldata.shape = "RECTANGLE"
        ldata.size = size_x
        ldata.size_y = size_y
        ldata.energy = energy
        ldata.color = color
        if hasattr(ldata, "spread"):
            ldata.spread = math.radians(spread_deg)
        lobj = bpy.data.objects.new(name, ldata)
        col.objects.link(lobj)
        lobj.parent = rig
        lobj.location = Vector(location)
        direction = Vector(target) - Vector(location)
        lobj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
        return lobj

    lights: dict[str, bpy.types.Object] = {"rig": rig}

    # 1. Calibrated Overhead-Side Key Softbox (soft wide spread -> ZERO hard rectangular beam on floor!)
    lights["key"] = add_area_light(
        "Light_Key_OverheadStrip",
        location=(-1.45, -1.70, 2.40),
        target=(0.0, 0.0, 0.56),
        energy=36.0,
        color=(0.98, 0.99, 1.00),
        size_x=1.70,
        size_y=0.55,
        spread_deg=128.0,
    )

    # 2. Hero Left-Rear Rim Strip (wide smooth spread + horizontal aim -> razor chamfers, ZERO bright floor puddle!)
    lights["rim_l"] = add_area_light(
        "Light_Rim_LeftStrip",
        location=(-2.35, 1.45, 1.10),
        target=(0.0, 0.0, 0.80),
        energy=88.0,
        color=(0.90, 0.95, 1.00),
        size_x=0.26,
        size_y=1.75,
        spread_deg=118.0,
    )

    # 3. Hero Right-Rear Rim Strip (gleams on titanium rails & right chamfers with smooth falloff)
    lights["rim_r"] = add_area_light(
        "Light_Rim_RightStrip",
        location=(2.30, 1.35, 1.02),
        target=(0.0, 0.0, 0.76),
        energy=70.0,
        color=(0.86, 0.93, 1.00),
        size_x=0.28,
        size_y=1.70,
        spread_deg=118.0,
    )

    # 4. Subtle Front-Right Fill Card (keeps deep carbon fiber & smoked visor optics crisp)
    lights["fill"] = add_area_light(
        "Light_Fill_FrontCard",
        location=(1.60, -1.80, 0.96),
        target=(0.0, 0.0, 0.60),
        energy=14.0,
        color=(0.94, 0.96, 1.00),
        size_x=1.45,
        size_y=1.10,
        spread_deg=125.0,
    )

    # 5. Low Bumper & Wheel Hub Micro-Kicker (angled DOWNWARD toward base -> ZERO upward reflection onto head chin!)
    lights["low_kicker"] = add_area_light(
        "Light_Low_BumperKicker",
        location=(-1.15, -1.45, 0.36),
        target=(0.0, -0.05, 0.11),
        energy=6.5,
        color=(0.96, 0.98, 1.00),
        size_x=0.85,
        size_y=0.18,
        spread_deg=65.0,
    )

    # 6. Subtle Editorial Backdrop Wall Gradient (aimed cleanly behind silhouette across all camera angles!)
    lights["backdrop"] = add_area_light(
        "Light_Backdrop_WallHalo",
        location=(0.0, 2.50, 1.55),
        target=(0.0, 7.20, 1.95),
        energy=135.0,
        color=(0.74, 0.82, 0.96),
        size_x=3.20,
        size_y=1.80,
        spread_deg=95.0,
    )

    world = bpy.data.worlds.new("Studio_World")
    bpy.context.scene.world = world
    wnt = world.node_tree
    bg = wnt.nodes.get("Background")
    if bg is not None:
        bg.inputs["Color"].default_value = hex_to_linear_rgba("#0D1017")
        bg.inputs["Strength"].default_value = 0.14

    return lights


# ---------------------------------------------------------------------------
# Cycles Configuration (Apple Silicon METAL w/ CPU Fallback + OIDN + AgX)
# ---------------------------------------------------------------------------


def configure_cycles(scene: bpy.types.Scene, samples: int, device_pref: str) -> str:
    scene.render.engine = "CYCLES"
    scene.cycles.samples = samples
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.018
    scene.cycles.seed = 42
    scene.cycles.use_denoising = True
    scene.cycles.denoiser = "OPENIMAGEDENOISE"
    if hasattr(scene.cycles, "denoising_use_gpu"):
        scene.cycles.denoising_use_gpu = False
    scene.cycles.max_bounces = 6
    scene.cycles.diffuse_bounces = 3
    scene.cycles.glossy_bounces = 3
    scene.cycles.transmission_bounces = 4
    scene.cycles.transparent_max_bounces = 4
    scene.cycles.caustics_reflective = False
    scene.cycles.caustics_refractive = False
    scene.cycles.sample_clamp_indirect = 6.0

    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "AgX - Medium High Contrast"
    scene.view_settings.exposure = 0.0
    scene.view_settings.gamma = 1.0

    used_device = "CPU"
    if device_pref in ("auto", "metal"):
        try:
            prefs = bpy.context.preferences.addons["cycles"].preferences
            prefs.compute_device_type = "METAL"
            prefs.refresh_devices()
            gpu_found = False
            for dev in prefs.devices:
                if dev.type == "METAL":
                    dev.use = True
                    gpu_found = True
                else:
                    dev.use = False
            if gpu_found:
                scene.cycles.device = "GPU"
                used_device = "METAL_GPU"
            else:
                scene.cycles.device = "CPU"
        except Exception:
            scene.cycles.device = "CPU"
    else:
        scene.cycles.device = "CPU"

    return used_device


# ---------------------------------------------------------------------------
# Crisp Subtle Footer Label Overlay ("ID v2 Concept CAD Render · Unbuilt")
# ---------------------------------------------------------------------------


def _load_clean_font() -> bpy.types.VectorFont | None:
    candidates = [
        "/System/Library/Fonts/HelveticaNeue.ttc",
        "/System/Library/Fonts/Avenir Next.ttc",
        "/System/Library/Fonts/Helvetica.ttc",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    ]
    for fp in candidates:
        if os.path.exists(fp):
            try:
                return bpy.data.fonts.load(fp, check_existing=True)
            except Exception:
                continue
    return None


def render_footer_overlay(width: int, height: int, cache: dict[tuple[int, int], np.ndarray]) -> np.ndarray:
    """Render a crisp, subtle Leica-grade RGBA footer overlay at (width, height)."""
    key = (width, height)
    if key in cache:
        return cache[key]

    hud_scene = bpy.data.scenes.new(f"HUD_{width}x{height}")
    hud_scene.render.engine = "CYCLES"
    hud_scene.cycles.device = "CPU"
    hud_scene.cycles.samples = 6
    hud_scene.cycles.use_denoising = False
    hud_scene.render.film_transparent = True
    hud_scene.render.resolution_x = width
    hud_scene.render.resolution_y = height
    hud_scene.render.resolution_percentage = 100
    hud_scene.render.image_settings.file_format = "PNG"
    hud_scene.render.image_settings.color_mode = "RGBA"
    hud_scene.view_settings.view_transform = "Standard"
    hud_scene.view_settings.look = "None"
    hud_scene.view_settings.exposure = 0.0
    hud_scene.view_settings.gamma = 1.0

    aspect = width / float(height)
    cam_data = bpy.data.cameras.new(f"HUD_Cam_{width}x{height}")
    cam_data.type = "ORTHO"
    cam_data.ortho_scale = aspect * 2.0
    cam_obj = bpy.data.objects.new(f"HUD_Cam_{width}x{height}", cam_data)
    hud_scene.collection.objects.link(cam_obj)
    cam_obj.location = Vector((0.0, 0.0, 2.0))
    hud_scene.camera = cam_obj

    def make_emit_mat(name: str, hex_col: str, alpha: float = 1.0) -> bpy.types.Material:
        m = bpy.data.materials.new(name)
        nt = m.node_tree
        nt.nodes.clear()
        out = nt.nodes.new("ShaderNodeOutputMaterial")
        emit = nt.nodes.new("ShaderNodeEmission")
        emit.inputs["Color"].default_value = hex_to_linear_rgba(hex_col)
        emit.inputs["Strength"].default_value = 1.0
        if alpha < 0.999:
            transp = nt.nodes.new("ShaderNodeBsdfTransparent")
            mix = nt.nodes.new("ShaderNodeMixShader")
            mix.inputs["Fac"].default_value = alpha
            nt.links.new(transp.outputs["BSDF"], mix.inputs[1])
            nt.links.new(emit.outputs["Emission"], mix.inputs[2])
            nt.links.new(mix.outputs["Shader"], out.inputs["Surface"])
        else:
            nt.links.new(emit.outputs["Emission"], out.inputs["Surface"])
        return m

    mat_bar = make_emit_mat("HUD_BarBg", "#0A0C10", alpha=0.74)
    mat_line = make_emit_mat("HUD_Hairline", "#7C828A", alpha=0.30)
    mat_orange = make_emit_mat("HUD_Orange", PALETTE["signal_orange"], alpha=1.0)
    mat_text_hi = make_emit_mat("HUD_TextHi", "#D6DCE5", alpha=0.95)
    mat_text_lo = make_emit_mat("HUD_TextLo", "#8E96A3", alpha=0.90)

    def add_quad(qname: str, x0: float, x1: float, y0: float, y1: float, z: float, mat: bpy.types.Material) -> None:
        bm = bmesh.new()
        v0 = bm.verts.new((x0, y0, z))
        v1 = bm.verts.new((x1, y0, z))
        v2 = bm.verts.new((x1, y1, z))
        v3 = bm.verts.new((x0, y1, z))
        bm.faces.new((v0, v1, v2, v3))
        mesh = bpy.data.meshes.new(qname)
        bm.to_mesh(mesh)
        bm.free()
        obj = bpy.data.objects.new(qname, mesh)
        hud_scene.collection.objects.link(obj)
        obj.data.materials.append(mat)

    bar_h = 0.084
    add_quad("HUD_FooterBar", -aspect, aspect, -1.0, -1.0 + bar_h, 0.0, mat_bar)
    add_quad("HUD_FooterLine", -aspect, aspect, -1.0 + bar_h, -1.0 + bar_h + 0.0020, 0.01, mat_line)
    pad_x = 0.055
    add_quad("HUD_OrangeTick", -aspect + pad_x, -aspect + pad_x + 0.008, -1.0 + 0.024, -1.0 + 0.060, 0.02, mat_orange)

    font = _load_clean_font()

    def add_hud_text(
        tname: str, body: str, x: float, y: float, size: float, align_x: str, mat: bpy.types.Material
    ) -> None:
        fc = bpy.data.curves.new(name=tname, type="FONT")
        fc.body = body
        fc.size = size
        fc.align_x = align_x
        fc.align_y = "CENTER"
        fc.space_character = 1.04
        if font is not None:
            fc.font = font
        obj = bpy.data.objects.new(tname, fc)
        hud_scene.collection.objects.link(obj)
        obj.location = Vector((x, y, 0.03))
        obj.data.materials.append(mat)

    add_hud_text(
        "HUD_LeftLabel",
        SUBTITLE_TEXT,
        x=-aspect + pad_x + 0.024,
        y=-1.0 + bar_h * 0.50,
        size=0.033,
        align_x="LEFT",
        mat=mat_text_lo,
    )
    add_hud_text(
        "HUD_RightDisclaimer",
        FOOTER_TEXT,
        x=aspect - pad_x,
        y=-1.0 + bar_h * 0.50,
        size=0.036,
        align_x="RIGHT",
        mat=mat_text_hi,
    )

    tmp_fd, tmp_png = tempfile.mkstemp(suffix=".png")
    os.close(tmp_fd)
    try:
        hud_scene.render.filepath = tmp_png
        bpy.ops.render.render(write_still=True, scene=hud_scene.name)
        img = bpy.data.images.load(tmp_png, check_existing=False)
        img.colorspace_settings.name = "Non-Color"
        arr = np.empty(width * height * 4, dtype=np.float32)
        img.pixels.foreach_get(arr)
        bpy.data.images.remove(img)
        rgba = arr.reshape((height, width, 4))
    finally:
        if os.path.exists(tmp_png):
            os.remove(tmp_png)
        bpy.data.scenes.remove(hud_scene)

    cache[key] = rgba
    return rgba


def composite_and_save_jpeg(base_png_path: str, hud_rgba: np.ndarray, out_jpg_path: Path, quality: int = 94) -> str:
    """Alpha-blend crisp HUD overlay onto rendered sRGB image and export clean high-quality JPEG."""
    img = bpy.data.images.load(base_png_path, check_existing=False)
    img.colorspace_settings.name = "Non-Color"
    w, h = img.size[0], img.size[1]
    base_flat = np.empty(w * h * 4, dtype=np.float32)
    img.pixels.foreach_get(base_flat)
    bpy.data.images.remove(img)

    base = base_flat.reshape((h, w, 4))
    lum = 0.2126 * base[:, :, 0] + 0.7152 * base[:, :, 1] + 0.0722 * base[:, :, 2]
    stats = (
        f"mean={float(lum.mean()):.3f} p50={float(np.percentile(lum, 50)):.3f} "
        f"p95={float(np.percentile(lum, 95)):.3f} p99={float(np.percentile(lum, 99)):.3f}"
    )

    alpha = hud_rgba[:, :, 3:4]
    out_srgb = base[:, :, :3] * (1.0 - alpha) + hud_rgba[:, :, :3] * alpha
    out_lin = np.ones((h, w, 4), dtype=np.float32)
    out_lin[:, :, :3] = srgb_array_to_linear(out_srgb)

    save_scene = bpy.data.scenes.new("SaveJPEG_Scene")
    save_scene.view_settings.view_transform = "Standard"
    save_scene.view_settings.look = "None"
    save_scene.view_settings.exposure = 0.0
    save_scene.view_settings.gamma = 1.0
    save_scene.render.image_settings.file_format = "JPEG"
    save_scene.render.image_settings.color_mode = "RGB"
    save_scene.render.image_settings.quality = quality

    out_img = bpy.data.images.new("CompOut", width=w, height=h, alpha=False, float_buffer=True)
    out_img.pixels.foreach_set(out_lin.ravel())
    out_jpg_path.parent.mkdir(parents=True, exist_ok=True)
    out_img.save_render(str(out_jpg_path), scene=save_scene)

    bpy.data.images.remove(out_img)
    bpy.data.scenes.remove(save_scene)
    return stats


# ---------------------------------------------------------------------------
# Camera Framing & Render Execution
# ---------------------------------------------------------------------------


def render_shots(
    scene: bpy.types.Scene,
    lights: dict[str, bpy.types.Object],
    shots: list[ShotSpec],
    out_dir: Path,
) -> None:
    cam_data = bpy.data.cameras.new("RenderCam")
    cam_data.sensor_width = 36.0
    cam_data.clip_start = 0.05
    cam_data.clip_end = 50.0
    cam_obj = bpy.data.objects.new("RenderCam", cam_data)
    scene.collection.objects.link(cam_obj)
    scene.camera = cam_obj

    base_rim_l = lights["rim_l"].data.energy
    base_rim_r = lights["rim_r"].data.energy
    hud_cache: dict[tuple[int, int], np.ndarray] = {}

    for spec in shots:
        cam_obj.location = Vector(spec.location)
        target_vec = Vector(spec.target)
        direction = target_vec - cam_obj.location
        cam_obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
        cam_data.lens = spec.lens_mm

        if spec.dof_fstop is not None:
            cam_data.dof.use_dof = True
            cam_data.dof.focus_distance = max(0.2, direction.length + spec.focus_offset)
            cam_data.dof.aperture_fstop = spec.dof_fstop
        else:
            cam_data.dof.use_dof = False

        # Rotate main lighting rig & track backdrop wall halo directly behind subject from active camera!
        lights["rig"].rotation_euler = Euler((0.0, 0.0, math.radians(spec.key_azimuth_deg)), "XYZ")
        cam_horiz = Vector((spec.target[0] - spec.location[0], spec.target[1] - spec.location[1], 0.0))
        if cam_horiz.length > 1e-4:
            cam_horiz.normalize()
            bd_loc = cam_horiz * 2.50 + Vector((0.0, 0.0, 1.55))
            bd_tgt = cam_horiz * 7.20 + Vector((0.0, 0.0, 1.95))
            lights["backdrop"].parent = None
            lights["backdrop"].location = bd_loc
            lights["backdrop"].rotation_euler = (bd_tgt - bd_loc).to_track_quat("-Z", "Y").to_euler()
        lights["rim_l"].data.energy = base_rim_l * spec.rim_boost
        lights["rim_r"].data.energy = base_rim_r * spec.rim_boost

        scene.render.resolution_x = spec.width
        scene.render.resolution_y = spec.height
        scene.render.resolution_percentage = 100
        scene.render.image_settings.file_format = "PNG"
        scene.render.image_settings.color_mode = "RGB"

        tmp_fd, tmp_png = tempfile.mkstemp(suffix=".png")
        os.close(tmp_fd)
        try:
            scene.render.filepath = tmp_png
            print(f"[id-v2] Rendering {spec.shot_id} ({spec.width}x{spec.height}) -> {spec.filename}", flush=True)
            bpy.ops.render.render(write_still=True)
            hud_rgba = render_footer_overlay(spec.width, spec.height, hud_cache)
            out_path = out_dir / spec.filename
            stats = composite_and_save_jpeg(tmp_png, hud_rgba, out_path, quality=94)
            print(f"[id-v2] Saved {out_path} ({stats})", flush=True)
        finally:
            if os.path.exists(tmp_png):
                os.remove(tmp_png)


def build_h1a_id_v2_scene() -> tuple[bpy.types.Scene, dict[str, bpy.types.Object]]:
    clear_scene()
    scene = bpy.context.scene
    root_col = get_or_create_collection("RWC_H1A_ID_v2")
    mats = build_materials()

    build_amr_base(mats, root_col)
    build_twin_rail_spine(mats, root_col)
    build_torso(mats, root_col)
    build_head_gimbal(mats, root_col)

    # Right Arm (-X): poised industrial stance opening Gen 2 ridged organ claw clearly toward camera & clear of spine
    r_wrist = build_arm(
        side=-1.0,
        mats=mats,
        root_col=root_col,
        shoulder_pitch_deg=18.0,
        shoulder_splay_deg=9.0,
        elbow_pitch_deg=42.0,
        wrist_pitch_deg=-24.0,
        wrist_roll_deg=-22.0,
        tool_kind="gen2_claw",
    )
    # Left Arm (+X): balanced complementary industrial stance carrying Style A dual-finger parallel manipulator
    l_wrist = build_arm(
        side=+1.0,
        mats=mats,
        root_col=root_col,
        shoulder_pitch_deg=14.0,
        shoulder_splay_deg=6.0,
        elbow_pitch_deg=44.0,
        wrist_pitch_deg=-10.0,
        wrist_roll_deg=-22.0,
        tool_kind="parallel_gripper",
    )
    print(
        f"[id-v2] Arm wrist anchors: right=({r_wrist.x:.3f}, {r_wrist.y:.3f}, {r_wrist.z:.3f}) "
        f"left=({l_wrist.x:.3f}, {l_wrist.y:.3f}, {l_wrist.z:.3f})",
        flush=True,
    )

    lights = build_studio(mats, root_col)
    return scene, lights


def parse_args(argv: list[str]) -> argparse.Namespace:
    if "--" in argv:
        argv = argv[argv.index("--") + 1 :]
    else:
        argv = []

    parser = argparse.ArgumentParser(description="Build and render RWC-H1A ID-v2 Style A studio shots.")
    parser.add_argument(
        "--shots",
        default="all",
        help="Comma-separated shot IDs (hero,front34,rear34,head_torso,wrist_base) or 'all'.",
    )
    parser.add_argument("--samples", type=int, default=128, help="Cycles render samples per shot (default: 128).")
    parser.add_argument(
        "--device",
        choices=("auto", "metal", "cpu"),
        default="auto",
        help="Cycles compute device preference (default: auto -> METAL w/ CPU fallback).",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=Path(__file__).resolve().parent / "renders",
        help="Output directory for rendered JPEGs.",
    )
    parser.add_argument("--save-blend", type=Path, default=None, help="Optional path to save .blend file.")
    return parser.parse_args(argv)


def main() -> None:
    args = parse_args(sys.argv)
    scene, lights = build_h1a_id_v2_scene()
    used_device = configure_cycles(scene, samples=args.samples, device_pref=args.device)
    print(f"[id-v2] Cycles configured: device={used_device}, samples={args.samples}, AgX Medium High Contrast")

    if args.save_blend is not None:
        args.save_blend.parent.mkdir(parents=True, exist_ok=True)
        bpy.ops.wm.save_as_mainfile(filepath=str(args.save_blend))
        print(f"[id-v2] Saved blend -> {args.save_blend}")

    if args.shots.strip().lower() == "all":
        selected = list(SHOTS)
    else:
        wanted = {s.strip() for s in args.shots.split(",") if s.strip()}
        selected = [s for s in SHOTS if s.shot_id in wanted]
        if not selected:
            valid = ", ".join(s.shot_id for s in SHOTS)
            raise SystemExit(f"No valid shots matched '{args.shots}'. Valid IDs: {valid}")

    render_shots(scene, lights, selected, args.out_dir)


if __name__ == "__main__":
    main()
