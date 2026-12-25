#!/usr/bin/env python3
"""Reusable Blender 5.3.1 Cycles PBR Studio Engine for RealWorldClaw (Style A CMF).

Implements the canonical Style A — Cold Charcoal Industrial Hardware standard
defined in `docs/design/RWC-ID-CMF-001.md` and `hardware/render-studio/cmf_tokens.json`:
  - Cycles on Apple Silicon METAL GPU (with automatic CPU fallback + OpenImageDenoise)
  - AgX color management (`AgX - Medium High Contrast`)
  - All 6 canonical Style A procedural PBR shaders + brushed aluminum prop + obsidian floor
  - Scale-invariant 3-point Leica/DJI studio lighting rig (works from 20 mm 1U to 1.1 m H1A)
  - Procedural ISO 4762 M2/M3 socket-head cap screw builder (`bmesh`)
  - Clean unobtrusive CAD-render honesty footer captioning via PIL

CLI usage:
  /Applications/Blender.app/Contents/MacOS/Blender --background --python \\
    hardware/render-studio/rwc_studio.py -- \\
    --stl hardware/organ-compiler/stl/so101_wrist_dock.stl \\
    --out /tmp/preview.jpg --preset hero --caption "CAD Render · Unprinted"
"""

from __future__ import annotations

import argparse
import json
import math
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

sys.dont_write_bytecode = True

STUDIO_DIR = Path(__file__).resolve().parent
DEFAULT_TOKENS_PATH = STUDIO_DIR / "cmf_tokens.json"

try:
    import bmesh  # type: ignore[import-not-found]
    import bpy  # type: ignore[import-not-found]
    from mathutils import Euler, Vector  # type: ignore[import-not-found]

    HAS_BLENDER = True
except ImportError:
    bmesh = None  # type: ignore[assignment]
    bpy = None  # type: ignore[assignment]
    Euler = None  # type: ignore[assignment]
    Vector = None  # type: ignore[assignment]
    HAS_BLENDER = False


def _require_blender() -> None:
    if not HAS_BLENDER or bpy is None:
        raise RuntimeError(
            "rwc_studio.py rendering APIs require Blender's embedded Python (`bpy`). "
            "Invoke via: blender --background --python hardware/render-studio/rwc_studio.py -- ..."
        )


# ---------------------------------------------------------------------------
# CMF Tokens & Color Conversion (Pure Python, usable without Blender)
# ---------------------------------------------------------------------------


def load_cmf_tokens(path: str | Path | None = None) -> dict[str, Any]:
    """Load machine-readable Style A CMF & studio lighting tokens."""
    tok_path = DEFAULT_TOKENS_PATH if path is None else Path(path)
    return json.loads(tok_path.read_text(encoding="utf-8"))


def _srgb_channel_to_linear(channel_u8: int) -> float:
    c = channel_u8 / 255.0
    if c <= 0.04045:
        return c / 12.92
    return ((c + 0.055) / 1.055) ** 2.4


def srgb_hex_to_linear_rgba(hex_color: str, alpha: float = 1.0) -> tuple[float, float, float, float]:
    """Convert `#RRGGBB` sRGB hex into exact IEC 61966-2-1 linear RGBA tuple."""
    hx = hex_color.strip().lstrip("#")
    if len(hx) != 6:
        raise ValueError(f"Expected 6-digit hex color, got {hex_color!r}")
    r = _srgb_channel_to_linear(int(hx[0:2], 16))
    g = _srgb_channel_to_linear(int(hx[2:4], 16))
    b = _srgb_channel_to_linear(int(hx[4:6], 16))
    return (r, g, b, float(alpha))


# ---------------------------------------------------------------------------
# Cycles Engine, GPU/CPU Fallback & AgX Color Management
# ---------------------------------------------------------------------------


def reset_scene() -> Any:
    """Clear default Blender startup objects/lights/cameras for a clean studio build."""
    _require_blender()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    return bpy.context.scene


def configure_cycles_studio(
    scene: Any,
    *,
    samples: int = 96,
    width: int = 1600,
    height: int = 1000,
    prefer_gpu: bool = True,
    tokens: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Configure Blender 5.3.1 Cycles with Apple Silicon METAL GPU + CPU fallback + AgX."""
    _require_blender()
    tok = load_cmf_tokens() if tokens is None else tokens
    cm = tok["color_management"]

    scene.render.engine = "CYCLES"
    scene.cycles.samples = int(samples)
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.015
    scene.cycles.use_denoising = True
    if hasattr(scene.cycles, "denoiser"):
        scene.cycles.denoiser = str(cm.get("denoiser", "OPENIMAGEDENOISE"))
    scene.cycles.seed = 0
    scene.cycles.max_bounces = 8
    scene.cycles.diffuse_bounces = 4
    scene.cycles.glossy_bounces = 4
    scene.cycles.transmission_bounces = 6
    scene.cycles.transparent_max_bounces = 6
    scene.cycles.sample_clamp_indirect = 8.0

    # Configure GPU (Apple Silicon METAL / CUDA / OPTIX) with safe CPU fallback
    active_device = "CPU"
    if prefer_gpu:
        try:
            prefs = bpy.context.preferences.addons["cycles"].preferences
            for backend in (str(cm.get("preferred_device", "METAL")), "METAL", "OPTIX", "CUDA"):
                try:
                    prefs.compute_device_type = backend
                    prefs.refresh_devices()
                    gpu_devs = [d for d in prefs.devices if d.type == backend]
                    if gpu_devs:
                        for d in prefs.devices:
                            d.use = d.type == backend
                        scene.cycles.device = "GPU"
                        active_device = f"GPU:{backend}"
                        break
                except Exception:  # noqa: BLE001
                    continue
        except Exception:  # noqa: BLE001
            active_device = "CPU"
    if active_device == "CPU":
        scene.cycles.device = "CPU"

    # AgX color management
    scene.view_settings.view_transform = str(cm.get("view_transform", "AgX"))
    look_target = str(cm.get("look", "AgX - Medium High Contrast"))
    for cand in (look_target, "AgX - Medium High Contrast", "Medium High Contrast", "None"):
        try:
            scene.view_settings.look = cand
            break
        except Exception:  # noqa: BLE001
            continue
    scene.view_settings.exposure = float(cm.get("exposure", 0.0))
    scene.view_settings.gamma = float(cm.get("gamma", 1.0))

    # Output format
    scene.render.resolution_x = int(width)
    scene.render.resolution_y = int(height)
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "JPEG"
    scene.render.image_settings.quality = 94
    scene.render.image_settings.color_mode = "RGB"

    return {
        "engine": scene.render.engine,
        "device": active_device,
        "samples": scene.cycles.samples,
        "view_transform": scene.view_settings.view_transform,
        "look": scene.view_settings.look,
        "resolution": [int(width), int(height)],
    }


# ---------------------------------------------------------------------------
# Procedural Style A Cycles PBR Shader Library
# ---------------------------------------------------------------------------


def _set_bsdf_input(bsdf: Any, name: str, value: Any) -> None:
    sock = bsdf.inputs.get(name)
    if sock is not None:
        sock.default_value = value


def _get_socket(sockets: Any, name: str, sock_type: str) -> Any:
    """Resolve a Blender 4/5 multi-type node socket (e.g., ShaderNodeMix RGBA vs FLOAT)."""
    for sock in sockets:
        if sock.name == name and sock.type == sock_type:
            return sock
    return sockets[name]


def _new_material_tree(name: str) -> tuple[Any, Any, Any, Any]:
    mat = bpy.data.materials.get(name)
    if mat is None:
        mat = bpy.data.materials.new(name=name)
    if mat.node_tree is None:
        mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (600, 0)
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (260, 0)
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    tex_coord = nt.nodes.new("ShaderNodeTexCoord")
    tex_coord.location = (-860, 0)
    return mat, nt, bsdf, tex_coord


def _build_petg_cf_material(name: str, cfg: dict[str, Any]) -> Any:
    """Matte carbon-fiber PETG-CF with authentic 0.2 mm Z-layer bump + micro-flake roughness."""
    mat, nt, bsdf, tex_coord = _new_material_tree(name)
    base_rgba = srgb_hex_to_linear_rgba(cfg["srgb_hex"])
    bump_cfg = cfg.get("bump", {})
    layer_h_m = float(bump_cfg.get("fdm_layer_height_mm", 0.2)) * 0.001
    flake_scale = float(bump_cfg.get("carbon_flake_scale", 1400.0))
    rough_base = float(cfg["roughness"])
    rough_var = float(bump_cfg.get("roughness_variation", 0.08))

    # Carbon micro-flake noise (Object coords -> metric scale)
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.location = (-560, 180)
    noise.inputs["Scale"].default_value = flake_scale
    noise.inputs["Detail"].default_value = 6.0
    noise.inputs["Roughness"].default_value = 0.65
    nt.links.new(tex_coord.outputs["Object"], noise.inputs["Vector"])

    # Subtle base-color micro-flake modulation (explicit RGBA sockets for Blender 4/5 ShaderNodeMix)
    mix_col = nt.nodes.new("ShaderNodeMix")
    mix_col.data_type = "RGBA"
    mix_col.location = (-120, 260)
    sock_fac = _get_socket(mix_col.inputs, "Factor", "VALUE")
    sock_a = _get_socket(mix_col.inputs, "A", "RGBA")
    sock_b = _get_socket(mix_col.inputs, "B", "RGBA")
    sock_res = _get_socket(mix_col.outputs, "Result", "RGBA")
    sock_a.default_value = (
        base_rgba[0] * 0.86,
        base_rgba[1] * 0.86,
        base_rgba[2] * 0.86,
        1.0,
    )
    sock_b.default_value = (
        base_rgba[0] * 1.24,
        base_rgba[1] * 1.24,
        base_rgba[2] * 1.24,
        1.0,
    )
    nt.links.new(noise.outputs["Fac"], sock_fac)
    nt.links.new(sock_res, bsdf.inputs["Base Color"])

    # Micro-flake roughness modulation
    map_r = nt.nodes.new("ShaderNodeMapRange")
    map_r.location = (-120, 40)
    map_r.inputs["From Min"].default_value = 0.25
    map_r.inputs["From Max"].default_value = 0.75
    map_r.inputs["To Min"].default_value = max(0.15, rough_base - rough_var)
    map_r.inputs["To Max"].default_value = min(0.85, rough_base + rough_var)
    nt.links.new(noise.outputs["Fac"], map_r.inputs["Value"])
    nt.links.new(map_r.outputs["Result"], bsdf.inputs["Roughness"])

    # Exact 0.2 mm FDM Z-layer periodic bump: sin(2*pi*z / layer_h_m)
    sep_xyz = nt.nodes.new("ShaderNodeSeparateXYZ")
    sep_xyz.location = (-600, -240)
    nt.links.new(tex_coord.outputs["Object"], sep_xyz.inputs["Vector"])

    mul_z = nt.nodes.new("ShaderNodeMath")
    mul_z.operation = "MULTIPLY"
    mul_z.location = (-400, -240)
    mul_z.inputs[1].default_value = (2.0 * math.pi) / max(1e-5, layer_h_m)
    nt.links.new(sep_xyz.outputs["Z"], mul_z.inputs[0])

    sin_z = nt.nodes.new("ShaderNodeMath")
    sin_z.operation = "SINE"
    sin_z.location = (-220, -240)
    nt.links.new(mul_z.outputs["Value"], sin_z.inputs[0])

    bump_layer = nt.nodes.new("ShaderNodeBump")
    bump_layer.location = (-40, -240)
    bump_layer.inputs["Strength"].default_value = float(bump_cfg.get("layer_bump_strength", 0.22))
    bump_layer.inputs["Distance"].default_value = 0.00008
    nt.links.new(sin_z.outputs["Value"], bump_layer.inputs["Height"])

    bump_flake = nt.nodes.new("ShaderNodeBump")
    bump_flake.location = (110, -160)
    bump_flake.inputs["Strength"].default_value = float(bump_cfg.get("carbon_flake_bump_strength", 0.14))
    bump_flake.inputs["Distance"].default_value = 0.00005
    nt.links.new(noise.outputs["Fac"], bump_flake.inputs["Height"])
    nt.links.new(bump_layer.outputs["Normal"], bump_flake.inputs["Normal"])
    nt.links.new(bump_flake.outputs["Normal"], bsdf.inputs["Normal"])

    _set_bsdf_input(bsdf, "Metallic", float(cfg.get("metallic", 0.0)))
    _set_bsdf_input(bsdf, "Specular IOR Level", float(cfg.get("specular_ior_level", 0.45)))
    _set_bsdf_input(bsdf, "IOR", float(cfg.get("ior", 1.5)))
    _set_bsdf_input(bsdf, "Anisotropic", float(cfg.get("anisotropic", 0.18)))
    _set_bsdf_input(bsdf, "Coat Weight", float(cfg.get("coat_weight", 0.04)))
    _set_bsdf_input(bsdf, "Coat Roughness", float(cfg.get("coat_roughness", 0.35)))
    return mat


def _build_micro_grain_material(name: str, cfg: dict[str, Any]) -> Any:
    """Generic Style A matte-polymer, anodized metal, or studio floor shader with micro-bump."""
    mat, nt, bsdf, tex_coord = _new_material_tree(name)
    base_rgba = srgb_hex_to_linear_rgba(cfg["srgb_hex"])
    bump_cfg = cfg.get("bump", {})
    rough_base = float(cfg["roughness"])
    rough_var = float(bump_cfg.get("roughness_variation", 0.04))

    _set_bsdf_input(bsdf, "Base Color", base_rgba)
    _set_bsdf_input(bsdf, "Metallic", float(cfg.get("metallic", 0.0)))
    _set_bsdf_input(bsdf, "Specular IOR Level", float(cfg.get("specular_ior_level", 0.5)))
    _set_bsdf_input(bsdf, "IOR", float(cfg.get("ior", 1.5)))
    _set_bsdf_input(bsdf, "Anisotropic", float(cfg.get("anisotropic", 0.0)))
    _set_bsdf_input(bsdf, "Coat Weight", float(cfg.get("coat_weight", 0.0)))
    _set_bsdf_input(bsdf, "Coat Roughness", float(cfg.get("coat_roughness", 0.25)))

    scale = float(
        bump_cfg.get(
            "micro_grain_scale",
            bump_cfg.get("micro_blast_scale", bump_cfg.get("micro_brush_scale", 1800.0)),
        )
    )
    strength = float(
        bump_cfg.get(
            "micro_grain_strength",
            bump_cfg.get("micro_blast_strength", bump_cfg.get("micro_brush_strength", 0.03)),
        )
    )

    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.location = (-460, -80)
    noise.inputs["Scale"].default_value = scale
    noise.inputs["Detail"].default_value = 5.0
    noise.inputs["Roughness"].default_value = 0.6
    nt.links.new(tex_coord.outputs["Object"], noise.inputs["Vector"])

    map_r = nt.nodes.new("ShaderNodeMapRange")
    map_r.location = (-120, 40)
    map_r.inputs["From Min"].default_value = 0.25
    map_r.inputs["From Max"].default_value = 0.75
    map_r.inputs["To Min"].default_value = max(0.05, rough_base - rough_var)
    map_r.inputs["To Max"].default_value = min(0.95, rough_base + rough_var)
    nt.links.new(noise.outputs["Fac"], map_r.inputs["Value"])
    nt.links.new(map_r.outputs["Result"], bsdf.inputs["Roughness"])

    bump = nt.nodes.new("ShaderNodeBump")
    bump.location = (40, -180)
    bump.inputs["Strength"].default_value = strength
    bump.inputs["Distance"].default_value = 0.000025
    nt.links.new(noise.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    return mat


def _build_smoked_optics_material(name: str, cfg: dict[str, Any]) -> Any:
    """Flush dark smoked polycarbonate optical visor (IOR 1.58 fresnel, zero cartoon eyes)."""
    mat, _nt, bsdf, _tex_coord = _new_material_tree(name)
    _set_bsdf_input(bsdf, "Base Color", srgb_hex_to_linear_rgba(cfg["srgb_hex"]))
    _set_bsdf_input(bsdf, "Metallic", 0.0)
    _set_bsdf_input(bsdf, "Roughness", float(cfg.get("roughness", 0.06)))
    _set_bsdf_input(bsdf, "Specular IOR Level", float(cfg.get("specular_ior_level", 0.55)))
    _set_bsdf_input(bsdf, "IOR", float(cfg.get("ior", 1.58)))
    _set_bsdf_input(bsdf, "Transmission Weight", float(cfg.get("transmission_weight", 0.28)))
    _set_bsdf_input(bsdf, "Coat Weight", float(cfg.get("coat_weight", 0.5)))
    _set_bsdf_input(bsdf, "Coat Roughness", float(cfg.get("coat_roughness", 0.03)))
    return mat


def build_cmf_materials(tokens: dict[str, Any] | None = None) -> dict[str, Any]:
    """Build and return all Style A procedural Cycles PBR materials keyed by canonical ID."""
    _require_blender()
    tok = load_cmf_tokens() if tokens is None else tokens
    mats_cfg = tok["materials"]
    built: dict[str, Any] = {}
    for mat_id, cfg in mats_cfg.items():
        if mat_id == "PETG_CF_CHARCOAL":
            built[mat_id] = _build_petg_cf_material(mat_id, cfg)
        elif mat_id == "SMOKED_OPTICS_VISOR":
            built[mat_id] = _build_smoked_optics_material(mat_id, cfg)
        else:
            built[mat_id] = _build_micro_grain_material(mat_id, cfg)
    return built


# ---------------------------------------------------------------------------
# Studio Stage, Seamless Obsidian Sweep & Scale-Invariant 3-Point Lighting
# ---------------------------------------------------------------------------


def _polar_point(center: tuple[float, float, float], radius: float, az_deg: float, el_deg: float) -> tuple[float, float, float]:
    az = math.radians(az_deg)
    el = math.radians(el_deg)
    cx, cy, cz = center
    x = cx + radius * math.cos(el) * math.sin(az)
    y = cy - radius * math.cos(el) * math.cos(az)
    z = cz + radius * math.sin(el)
    return (x, y, z)


def _aim_object_at(obj: Any, target: tuple[float, float, float]) -> None:
    direction = Vector(target) - obj.location
    obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()


def build_studio_stage(
    subject_center: tuple[float, float, float],
    subject_size: float,
    *,
    materials: dict[str, Any] | None = None,
    tokens: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Create dark obsidian studio floor/cyclorama, dark world, and 3-point + strip lighting."""
    _require_blender()
    tok = load_cmf_tokens() if tokens is None else tokens
    mats = build_cmf_materials(tok) if materials is None else materials
    light_cfg = tok["studio_lighting"]
    scene = bpy.context.scene

    # World obsidian void (low ambient so 3-point softboxes sculpt shadows cleanly)
    world = bpy.data.worlds.get("RWC_Studio_World")
    if world is None:
        world = bpy.data.worlds.new("RWC_Studio_World")
    scene.world = world
    if world.node_tree is None:
        world.use_nodes = True
    wnt = world.node_tree
    wnt.nodes.clear()
    wout = wnt.nodes.new("ShaderNodeOutputWorld")
    wbg = wnt.nodes.new("ShaderNodeBackground")
    wbg.inputs["Color"].default_value = srgb_hex_to_linear_rgba(light_cfg["world_void_hex"])
    wbg.inputs["Strength"].default_value = float(light_cfg.get("world_strength", 0.22))
    wnt.links.new(wbg.outputs["Background"], wout.inputs["Surface"])

    # Seamless obsidian studio floor grounded at z = 0.0
    r_ref = max(0.02, float(subject_size) * 0.5)
    floor_radius = r_ref * 28.0
    bm = bmesh.new()
    bmesh.ops.create_circle(bm, cap_ends=True, radius=floor_radius, segments=64)
    mesh = bpy.data.meshes.new("RWC_Obsidian_Floor_Mesh")
    bm.to_mesh(mesh)
    bm.free()
    floor_obj = bpy.data.objects.new("RWC_Obsidian_Floor", mesh)
    floor_obj.location = (subject_center[0], subject_center[1], 0.0)
    floor_obj.data.materials.append(mats["OBSIDIAN_STUDIO_FLOOR"])
    scene.collection.objects.link(floor_obj)

    # Scale-invariant 3-point + overhead hairline strip lighting
    created_lights: list[str] = []
    for lname in ("key_light", "rim_light", "fill_light", "overhead_strip"):
        lcfg = light_cfg[lname]
        dist = r_ref * float(lcfg["distance_mult"])
        loc = _polar_point(subject_center, dist, float(lcfg["azimuth_deg"]), float(lcfg["elevation_deg"]))
        ldata = bpy.data.lights.new(name=f"RWC_{lname}", type="AREA")
        ldata.shape = "RECTANGLE"
        base_sz = r_ref * float(lcfg["size_mult"])
        ldata.size = base_sz * (1.8 if lname in ("rim_light", "overhead_strip") else 1.2)
        ldata.size_y = base_sz * (0.45 if lname in ("rim_light", "overhead_strip") else 0.9)
        ldata.color = tuple(float(c) for c in lcfg["color_linear_rgb"])
        # Inverse-square invariance: E = E_1m * d^2
        ldata.energy = float(lcfg["energy_at_1m_w"]) * (dist**2)
        if hasattr(ldata, "spread"):
            default_spread = 55.0 if lname == "rim_light" else 75.0
            ldata.spread = math.radians(float(lcfg.get("spread_deg", default_spread)))
        lobj = bpy.data.objects.new(name=f"RWC_{lname}", object_data=ldata)
        lobj.location = loc
        _aim_object_at(lobj, subject_center)
        scene.collection.objects.link(lobj)
        created_lights.append(lobj.name)

    return {
        "floor": floor_obj.name,
        "lights": created_lights,
        "reference_radius_m": round(r_ref, 5),
    }


# ---------------------------------------------------------------------------
# Camera Framing Helper (with Subtle Physical Shallow Depth of Field)
# ---------------------------------------------------------------------------


def setup_studio_camera(
    subject_center: tuple[float, float, float],
    subject_size: float,
    *,
    preset: str = "hero",
    lens_mm: float | None = None,
    dof_fstop: float | None = None,
    azimuth_deg: float | None = None,
    elevation_deg: float | None = None,
    tokens: dict[str, Any] | None = None,
) -> Any:
    """Create, frame, and activate a studio camera with physical DOF locked to subject_center."""
    _require_blender()
    tok = load_cmf_tokens() if tokens is None else tokens
    presets = tok["camera_presets"]
    if preset not in presets:
        raise ValueError(f"Unknown camera preset {preset!r} (expected one of {sorted(presets.keys())})")
    pcfg = presets[preset]

    lens = float(pcfg["lens_mm"] if lens_mm is None else lens_mm)
    az = float(pcfg["azimuth_deg"] if azimuth_deg is None else azimuth_deg)
    el = float(pcfg["elevation_deg"] if elevation_deg is None else elevation_deg)
    margin = float(pcfg.get("distance_margin", 1.38))
    fstop = float(pcfg["dof_fstop"] if dof_fstop is None else dof_fstop)

    scene = bpy.context.scene
    sensor_w = 36.0
    aspect = max(0.5, float(scene.render.resolution_x) / max(1.0, float(scene.render.resolution_y)))
    sensor_h = sensor_w / aspect
    hfov_rad = 2.0 * math.atan(sensor_w / (2.0 * lens))
    vfov_rad = 2.0 * math.atan(sensor_h / (2.0 * lens))
    fov_min = min(hfov_rad, vfov_rad)
    radius = max(0.015, float(subject_size) * 0.5)
    dist = (radius / math.tan(fov_min * 0.5)) * margin
    # Macro magnification DOF compensation: keep small CAD parts (<240 mm) crisp front-to-back
    macro_fstop_mult = max(1.0, 0.12 / radius)
    effective_fstop = min(22.0, fstop * macro_fstop_mult)

    cam_data = bpy.data.cameras.new(name=f"RWC_Cam_{preset}")
    cam_data.lens = lens
    cam_data.sensor_width = sensor_w
    cam_data.clip_start = max(0.001, dist * 0.02)
    cam_data.clip_end = max(10.0, dist * 50.0)
    cam_data.dof.use_dof = True
    cam_data.dof.focus_distance = dist
    cam_data.dof.aperture_fstop = effective_fstop

    cam_obj = bpy.data.objects.new(name=f"RWC_Cam_{preset}", object_data=cam_data)
    cam_obj.location = _polar_point(subject_center, dist, az, el)
    _aim_object_at(cam_obj, subject_center)
    scene.collection.objects.link(cam_obj)
    scene.camera = cam_obj
    return cam_obj


# ---------------------------------------------------------------------------
# Procedural ISO 4762 M2 / M3 Socket-Head Cap Screw Builder
# ---------------------------------------------------------------------------


ISO4762_DIMS_MM: dict[float, dict[str, float]] = {
    2.0: {"head_d": 3.8, "head_h": 2.0, "hex_af": 1.5, "hex_depth": 1.0, "chamfer": 0.22},
    2.5: {"head_d": 4.5, "head_h": 2.5, "hex_af": 2.0, "hex_depth": 1.2, "chamfer": 0.28},
    3.0: {"head_d": 5.5, "head_h": 3.0, "hex_af": 2.5, "hex_depth": 1.5, "chamfer": 0.32},
    4.0: {"head_d": 7.0, "head_h": 4.0, "hex_af": 3.0, "hex_depth": 2.0, "chamfer": 0.4},
}


def create_iso4762_socket_screw(
    name: str,
    *,
    m_size: float = 3.0,
    length_mm: float = 8.0,
    location: tuple[float, float, float] = (0.0, 0.0, 0.0),
    rotation_deg: tuple[float, float, float] = (0.0, 0.0, 0.0),
    material: Any = None,
    scale_mm_to_m: float = 0.001,
) -> Any:
    """Build a crisp procedural ISO 4762 M2/M2.5/M3/M4 socket-head cap screw with 3D hex drive."""
    _require_blender()
    spec = ISO4762_DIMS_MM.get(float(m_size), ISO4762_DIMS_MM[3.0])
    s = float(scale_mm_to_m)
    r_head = 0.5 * spec["head_d"] * s
    h_head = spec["head_h"] * s
    ch = spec["chamfer"] * s
    r_shank = 0.5 * float(m_size) * s
    l_shank = float(length_mm) * s
    # Circumradius of regular hexagon from across-flats: R = af / sqrt(3)
    r_hex = (spec["hex_af"] / math.sqrt(3.0)) * s
    d_hex = spec["hex_depth"] * s

    bm = bmesh.new()

    # 1. Shank below z = 0 (z in [-l_shank, 0])
    ret_shank = bmesh.ops.create_cone(
        bm,
        cap_ends=True,
        cap_tris=False,
        segments=24,
        radius1=r_shank * 0.92,
        radius2=r_shank,
        depth=l_shank,
    )
    bmesh.ops.translate(bm, verts=ret_shank["verts"], vec=(0.0, 0.0, -0.5 * l_shank))

    # 2. Head outer barrel (z in [0, h_head - ch]) + chamfered collar ring (z in [h_head - ch, h_head])
    segs = 36
    ring_bot = [
        bm.verts.new((r_head * math.cos(2 * math.pi * i / segs), r_head * math.sin(2 * math.pi * i / segs), 0.0))
        for i in range(segs)
    ]
    ring_mid = [
        bm.verts.new(
            (r_head * math.cos(2 * math.pi * i / segs), r_head * math.sin(2 * math.pi * i / segs), h_head - ch)
        )
        for i in range(segs)
    ]
    ring_top = [
        bm.verts.new(
            (
                (r_head - ch) * math.cos(2 * math.pi * i / segs),
                (r_head - ch) * math.sin(2 * math.pi * i / segs),
                h_head,
            )
        )
        for i in range(segs)
    ]
    # Inner hex rim at top & bottom of socket
    hex_top = [
        bm.verts.new(
            (r_hex * math.cos(2 * math.pi * (i // 6) / 6.0), r_hex * math.sin(2 * math.pi * (i // 6) / 6.0), h_head)
        )
        for i in range(segs)
    ]
    hex_verts_top = [
        bm.verts.new((r_hex * math.cos(2 * math.pi * k / 6.0), r_hex * math.sin(2 * math.pi * k / 6.0), h_head))
        for k in range(6)
    ]
    hex_verts_bot = [
        bm.verts.new(
            (r_hex * math.cos(2 * math.pi * k / 6.0), r_hex * math.sin(2 * math.pi * k / 6.0), h_head - d_hex)
        )
        for k in range(6)
    ]
    # Remove unused duplicate helper list cleanly
    for v in hex_top:
        bm.verts.remove(v)

    for i in range(segs):
        j = (i + 1) % segs
        bm.faces.new((ring_bot[i], ring_bot[j], ring_mid[j], ring_mid[i]))
        bm.faces.new((ring_mid[i], ring_mid[j], ring_top[j], ring_top[i]))
    bm.faces.new(list(reversed(ring_bot)))

    # Connect top outer chamfer ring to 6-vertex hex top opening cleanly via 6 sectors of 6 segments
    for k in range(6):
        k_next = (k + 1) % 6
        start_i = k * 6
        for step in range(6):
            i0 = (start_i + step) % segs
            i1 = (start_i + step + 1) % segs
            anchor = hex_verts_top[k] if step < 3 else hex_verts_top[k_next]
            bm.faces.new((ring_top[i0], ring_top[i1], anchor))
        mid_i = (start_i + 3) % segs
        bm.faces.new((hex_verts_top[k], ring_top[mid_i], hex_verts_top[k_next]))

    # Recessed hex socket walls & floor
    for k in range(6):
        k_next = (k + 1) % 6
        bm.faces.new((hex_verts_top[k], hex_verts_top[k_next], hex_verts_bot[k_next], hex_verts_bot[k]))
    bm.faces.new(hex_verts_bot)

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(f"{name}_Mesh")
    bm.to_mesh(mesh)
    bm.free()

    obj = bpy.data.objects.new(name, mesh)
    obj.location = location
    obj.rotation_euler = Euler(tuple(math.radians(a) for a in rotation_deg), "XYZ")
    for poly in obj.data.polygons:
        poly.use_smooth = True
    mod = obj.modifiers.new(name="EdgeSplit", type="EDGE_SPLIT")
    mod.split_angle = math.radians(32.0)
    if material is not None:
        obj.data.materials.append(material)
    bpy.context.scene.collection.objects.link(obj)
    return obj


# ---------------------------------------------------------------------------
# STL Import Helper (Grounded on z=0, Crisp Chamfer EdgeSplit)
# ---------------------------------------------------------------------------


def import_stl_centered(
    stl_path: str | Path,
    *,
    scale_mm_to_m: float = 0.001,
    material: Any = None,
    auto_smooth_deg: float = 32.0,
) -> tuple[Any, tuple[float, float, float], tuple[float, float, float]]:
    """Import an STL at true metric scale, center XY on origin, ground min_z at z=0.0."""
    _require_blender()
    p = Path(stl_path).resolve()
    if not p.is_file():
        raise FileNotFoundError(f"STL not found: {p}")

    before = set(bpy.data.objects)
    bpy.ops.wm.stl_import(filepath=str(p), global_scale=float(scale_mm_to_m), use_mesh_validate=True)
    new_objs = [o for o in bpy.data.objects if o not in before and o.type == "MESH"]
    if not new_objs:
        raise RuntimeError(f"Blender imported 0 mesh objects from {p}")
    obj = new_objs[0]

    bpy.context.view_layer.update()
    corners = [obj.matrix_world @ Vector(b) for b in obj.bound_box]
    min_x = min(v.x for v in corners)
    max_x = max(v.x for v in corners)
    min_y = min(v.y for v in corners)
    max_y = max(v.y for v in corners)
    min_z = min(v.z for v in corners)
    max_z = max(v.z for v in corners)

    obj.location.x -= 0.5 * (min_x + max_x)
    obj.location.y -= 0.5 * (min_y + max_y)
    obj.location.z -= min_z
    bpy.context.view_layer.update()

    for poly in obj.data.polygons:
        poly.use_smooth = True
    mod = obj.modifiers.new(name="EdgeSplit", type="EDGE_SPLIT")
    mod.split_angle = math.radians(auto_smooth_deg)

    if material is not None:
        obj.data.materials.clear()
        obj.data.materials.append(material)

    dims = (max_x - min_x, max_y - min_y, max_z - min_z)
    center = (0.0, 0.0, 0.5 * dims[2])
    return obj, center, dims


# ---------------------------------------------------------------------------
# Clean Unobtrusive CAD-Render Honesty Captioning (PIL in-process or host Python)
# ---------------------------------------------------------------------------


def _find_pil_python() -> str | None:
    """Locate a host Python interpreter with Pillow installed (zero machine-specific paths)."""
    candidates: list[str] = []
    for name in ("python3.12", "python3.13", "python3"):
        found = shutil.which(name)
        if found:
            candidates.append(found)
    for std_bin in ("/opt/homebrew/bin/python3.12", "/usr/local/bin/python3.12", "/usr/bin/python3"):
        if Path(std_bin).is_file() and std_bin not in candidates:
            candidates.append(std_bin)
    for py in candidates:
        proc = subprocess.run(
            [py, "-B", "-c", "import PIL.Image, PIL.ImageDraw, PIL.ImageFont"],
            capture_output=True,
            check=False,
        )
        if proc.returncode == 0:
            return py
    return None


def _apply_caption_in_process(
    image_path: Path,
    caption_text: str,
    *,
    tokens: dict[str, Any],
    font_size: int | None = None,
) -> None:
    from PIL import Image, ImageDraw, ImageFont  # type: ignore[import-not-found]

    cap_cfg = tokens["honesty_captions"]
    bg_rgba = tuple(int(x) for x in cap_cfg["badge_bg_rgba"])
    txt_rgb = tuple(int(x) for x in cap_cfg["badge_text_rgb"])
    acc_hex = str(cap_cfg["badge_accent_hex"]).lstrip("#")
    acc_rgba = (int(acc_hex[0:2], 16), int(acc_hex[2:4], 16), int(acc_hex[4:6], 16), 255)

    img = Image.open(image_path).convert("RGBA")
    w, h = img.size
    px_size = max(14, int(round(min(w, h) * 0.019))) if font_size is None else int(font_size)

    font = None
    for fpath in (
        "/System/Library/Fonts/HelveticaNeue.ttc",
        "/System/Library/Fonts/Helvetica.ttc",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    ):
        if Path(fpath).is_file():
            try:
                font = ImageFont.truetype(fpath, px_size)
                break
            except OSError:
                continue
    if font is None:
        font = ImageFont.load_default()

    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    bbox = draw.textbbox((0, 0), caption_text, font=font)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]

    pad_x = int(round(px_size * 0.72))
    pad_y = int(round(px_size * 0.42))
    margin = int(round(min(w, h) * 0.024))
    accent_w = max(2, int(round(px_size * 0.14)))

    box_w = accent_w + pad_x + tw + pad_x
    box_h = th + 2 * pad_y
    x0 = w - margin - box_w
    y0 = h - margin - box_h
    x1 = w - margin
    y1 = h - margin

    draw.rectangle([x0, y0, x1, y1], fill=bg_rgba)
    draw.rectangle([x0, y0, x0 + accent_w, y1], fill=acc_rgba)
    text_x = x0 + accent_w + pad_x - bbox[0]
    text_y = y0 + pad_y - bbox[1]
    draw.text((text_x, text_y), caption_text, font=font, fill=(*txt_rgb, 240))

    merged = Image.alpha_composite(img, overlay).convert("RGB")
    merged.save(image_path, format="JPEG", quality=94, optimize=True)


def add_caption(
    image_path: str | Path,
    caption_text: str,
    *,
    tokens: dict[str, Any] | None = None,
    font_size: int | None = None,
) -> bool:
    """Stamp an unobtrusive Leica-grade CAD-render honesty footer caption onto a JPEG."""
    p = Path(image_path).resolve()
    if not caption_text.strip():
        return False
    tok = load_cmf_tokens() if tokens is None else tokens
    try:
        _apply_caption_in_process(p, caption_text, tokens=tok, font_size=font_size)
        return True
    except ImportError:
        pil_py = _find_pil_python()
        if pil_py is None:
            return False
        cmd = [
            pil_py,
            "-B",
            str(Path(__file__).resolve()),
            "--caption-only",
            str(p),
            "--caption",
            caption_text,
        ]
        if font_size is not None:
            cmd.extend(["--font-size", str(int(font_size))])
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if proc.returncode != 0:
            raise RuntimeError(f"PIL caption helper failed: {proc.stderr.strip()}")
        return True


# ---------------------------------------------------------------------------
# CLI Entry Point (supports both Blender render mode & standalone --caption-only)
# ---------------------------------------------------------------------------


def _parse_cli_args(argv: list[str] | None = None) -> argparse.Namespace:
    raw = sys.argv[1:] if argv is None else list(argv)
    if "--" in raw:
        raw = raw[raw.index("--") + 1 :]
    ap = argparse.ArgumentParser(description="RealWorldClaw Style A Blender 5.3.1 Cycles Studio CLI.")
    ap.add_argument("--stl", type=Path, help="Input STL file (millimeters) to render in Style A studio.")
    ap.add_argument("--out", type=Path, help="Output JPEG path.")
    ap.add_argument("--preset", default="hero", help="Camera preset from cmf_tokens.json (default: hero).")
    ap.add_argument("--material", default="PETG_CF_CHARCOAL", help="Canonical material ID (default: PETG_CF_CHARCOAL).")
    ap.add_argument("--samples", type=int, default=96, help="Cycles sample count (default: 96).")
    ap.add_argument("--width", type=int, default=None, help="Override render width in pixels.")
    ap.add_argument("--height", type=int, default=None, help="Override render height in pixels.")
    ap.add_argument("--caption", default="CAD Render · Unprinted", help="Honest CAD render footer caption.")
    ap.add_argument("--demo-hardware", action="store_true", help="Place 2 procedural ISO 4762 M2 stainless screws beside the STL.")
    ap.add_argument("--caption-only", type=Path, default=None, help="Apply PIL footer caption to an existing JPEG without Blender.")
    ap.add_argument("--font-size", type=int, default=None, help="Optional caption font size in pixels.")
    return ap.parse_args(raw)


def render_single_stl(
    stl_path: Path,
    out_path: Path,
    *,
    preset: str = "hero",
    material_id: str = "PETG_CF_CHARCOAL",
    samples: int = 96,
    width: int | None = None,
    height: int | None = None,
    caption: str = "CAD Render · Unprinted",
    demo_hardware: bool = False,
) -> dict[str, Any]:
    """End-to-end single-STL Style A Cycles render workflow."""
    _require_blender()
    tokens = load_cmf_tokens()
    pcfg = tokens["camera_presets"][preset]
    w = int(pcfg["resolution"][0] if width is None else width)
    h = int(pcfg["resolution"][1] if height is None else height)

    scene = reset_scene()
    render_meta = configure_cycles_studio(scene, samples=samples, width=w, height=h, tokens=tokens)
    mats = build_cmf_materials(tokens)
    if material_id not in mats:
        raise ValueError(f"Unknown material_id {material_id!r} (expected one of {sorted(mats.keys())})")

    _obj, center, dims = import_stl_centered(stl_path, material=mats[material_id])
    span = math.sqrt(dims[0] ** 2 + dims[1] ** 2 + dims[2] ** 2)

    if demo_hardware:
        offset_x = 0.5 * dims[0] + 0.011
        create_iso4762_socket_screw(
            "ISO4762_M2_Stainless",
            m_size=2.0,
            length_mm=6.0,
            location=(offset_x, -0.008, 0.0019),
            rotation_deg=(90.0, 0.0, 28.0),
            material=mats["STEEL_SOCKET_HARDWARE"],
        )
        create_iso4762_socket_screw(
            "ISO4762_M2_BlackOxide",
            m_size=2.0,
            length_mm=6.0,
            location=(offset_x + 0.004, 0.006, 0.0019),
            rotation_deg=(90.0, 0.0, -32.0),
            material=mats["STEEL_SOCKET_BLACK_OXIDE"],
        )

    stage_meta = build_studio_stage(center, span, materials=mats, tokens=tokens)
    setup_studio_camera(center, span, preset=preset, tokens=tokens)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    scene.render.filepath = str(out_path.resolve())
    bpy.ops.render.render(write_still=True)

    captioned = add_caption(out_path, caption, tokens=tokens)
    return {
        "ok": True,
        "stl": stl_path.name,
        "out": str(out_path),
        "material": material_id,
        "preset": preset,
        "render": render_meta,
        "stage": stage_meta,
        "captioned": captioned,
        "caption": caption,
    }


def main(argv: list[str] | None = None) -> int:
    args = _parse_cli_args(argv)
    if args.caption_only is not None:
        tok = load_cmf_tokens()
        _apply_caption_in_process(args.caption_only, args.caption, tokens=tok, font_size=args.font_size)
        return 0
    if args.stl is None or args.out is None:
        print("rwc_studio.py: provide --stl <path> and --out <jpg> (or --caption-only <jpg>)", file=sys.stderr)
        return 2
    meta = render_single_stl(
        args.stl,
        args.out,
        preset=args.preset,
        material_id=args.material,
        samples=args.samples,
        width=args.width,
        height=args.height,
        caption=args.caption,
        demo_hardware=bool(args.demo_hardware),
    )
    print(json.dumps(meta, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
