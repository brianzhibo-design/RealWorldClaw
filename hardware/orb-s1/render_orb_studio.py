#!/usr/bin/env python3
"""Blender 5.3.1 Ultra-Light BLENDER_EEVEE Studio Renderer for `hardware/orb-s1/`.

Renders the 3 iconic serene architectural views of `RWC-ORB S1` (Ø200.0 mm sphere-foldable
desktop AI body) from its exact 1:1 desktop-printable STLs under `hardware/orb-s1/stl/`:

  1. `renders/orb_closed_sphere.jpg`  (1920x1200) Unbroken Ø200 mm volcanic-charcoal sphere
                                                  with 1.2 mm seam & whisper warm amber slit
  2. `renders/orb_unfolding_mid.jpg`  (1920x1200) Mid-unfold (t=0.55): clamshell petals parted
                                                  around warm-titanium pivots as arm rises
  3. `renders/orb_open_active.jpg`    (1920x1200) Fully unfolded (t=1.00): 5-DOF arm + smooth
                                                  Gen 2 crescent claw hovering over smoked glass

Hard host-load cap: strictly lightweight `BLENDER_EEVEE` (`nice -n 19 -t 2`, < 15 s total).
Honesty: every image carries subtle `CAD Render · Unprinted` footer. Zero non-stdlib top imports.

Usage:
    nice -n 19 /Applications/Blender.app/Contents/MacOS/Blender -t 2 --background \
        --python hardware/orb-s1/render_orb_studio.py -- [--samples 32] [--only all]
"""

from __future__ import annotations

import argparse
import math
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
STL_DIR = ROOT / "stl"
RENDERS_DIR = ROOT / "renders"

# Exact master sphere geometry constants matching cad/orb_s1.py ORB_CFG (mm)
DESK_Z_MM = -85.4
SEAM_HALF_MM = 0.6
PIVOT_CAP_X_MM = 95.8
PIVOT_CAP_R_MM = math.sqrt(100.0 ** 2 - PIVOT_CAP_X_MM ** 2)  # 28.68 mm
PIVOT_PIN_X_MM = 96.8
PIVOT_PIN_Z_MM = 0.0
SHOULDER_XYZ_MM = (0.0, 16.0, -36.0)
L1_MM = 92.0
L2_MM = 84.0
LINK1_THICK_MM = 11.0
LINK2_THICK_MM = 9.5


def _srgb_hex(hex_str: str) -> tuple[float, float, float, float]:
    h = hex_str.lstrip("#")
    vals = [int(h[i : i + 2], 16) / 255.0 for i in (0, 2, 4)]
    lin = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in vals]
    return (lin[0], lin[1], lin[2], 1.0)


CMF_LINEAR = {
    "VOLCANIC_CHARCOAL": _srgb_hex("#1F2228"),   # Velvety matte volcanic charcoal PETG-CF (#1A1C1F AgX look)
    "INNER_DARK": _srgb_hex("#16181D"),          # Quiet deep charcoal inner structure / servo body
    "WARM_TITANIUM": _srgb_hex("#A69F95"),       # Satin warm brushed titanium (#9B958C AgX look)
    "SMOKED_OPTICAL": _srgb_hex("#0E1014"),      # Dark smoked equatorial optical slit glass
    "AMBER_GLOW": _srgb_hex("#F29B38"),          # Whisper-thin warm amber status hairline
    "CINNABAR_DOT": _srgb_hex("#D9381E"),        # ONE restrained cinnabar wrist datum dot
    "SMOKED_GLASS": _srgb_hex("#49535E"),        # Dark-smoked target glass cylinder
    "SLATE_DESK": _srgb_hex("#23272F"),          # Dark honed slate gallery surface
    "WORLD_VOID": _srgb_hex("#181B22"),          # Calm architectural studio backdrop
}


def parse_args() -> argparse.Namespace:
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--samples", type=int, default=32, help="EEVEE TAA samples (default 32)")
    parser.add_argument(
        "--only",
        choices=["all", "closed", "mid", "open"],
        default="all",
        help="Render subset (default: all)",
    )
    parser.add_argument("--python312", default="/opt/homebrew/bin/python3.12", help="Python with PIL for footer")
    return parser.parse_args(argv)


# ---------------------------------------------------------------------------
# Ultra-Light BLENDER_EEVEE Scene, Materials, Lighting & Analytical Camera
# ---------------------------------------------------------------------------

def reset_scene(samples: int, res_x: int = 1920, res_y: int = 1200) -> None:
    import bpy

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_EEVEE"

    ee = scene.eevee
    ee.taa_render_samples = max(8, min(64, samples))
    if hasattr(ee, "use_shadows"):
        ee.use_shadows = True
    if hasattr(ee, "shadow_ray_count"):
        ee.shadow_ray_count = 2
    if hasattr(ee, "shadow_step_count"):
        ee.shadow_step_count = 8
    if hasattr(ee, "use_raytracing"):
        ee.use_raytracing = True
    if hasattr(ee, "use_fast_gi"):
        ee.use_fast_gi = True
    if hasattr(ee, "fast_gi_ray_count"):
        ee.fast_gi_ray_count = 2
    if hasattr(ee, "fast_gi_step_count"):
        ee.fast_gi_step_count = 8

    scene.render.resolution_x = res_x
    scene.render.resolution_y = res_y
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "JPEG"
    scene.render.image_settings.quality = 93

    scene.view_settings.view_transform = "AgX"
    try:
        scene.view_settings.look = "AgX - Medium High Contrast"
    except Exception:
        pass
    scene.view_settings.exposure = 0.52

    world = bpy.data.worlds.new("ORB_Serene_World")
    scene.world = world
    if world.node_tree is None:
        world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg is not None:
        bg.inputs["Color"].default_value = CMF_LINEAR["WORLD_VOID"]
        bg.inputs["Strength"].default_value = 0.62


def build_materials() -> dict[str, Any]:
    import bpy

    mats: dict[str, Any] = {}

    def _new(name: str):
        m = bpy.data.materials.new(name)
        if m.node_tree is None:
            m.use_nodes = True
        nt = m.node_tree
        return m, nt, nt.nodes.get("Principled BSDF")

    # 1. Velvety matte volcanic charcoal PETG-CF
    m, nt, bsdf = _new("ORB_CHARCOAL")
    bsdf.inputs["Base Color"].default_value = CMF_LINEAR["VOLCANIC_CHARCOAL"]
    bsdf.inputs["Metallic"].default_value = 0.0
    bsdf.inputs["Roughness"].default_value = 0.44
    bsdf.inputs["Specular IOR Level"].default_value = 0.34
    tc = nt.nodes.new("ShaderNodeTexCoord")
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 900.0
    noise.inputs["Detail"].default_value = 5.0
    nt.links.new(tc.outputs["Object"], noise.inputs["Vector"])
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.035
    bump.inputs["Distance"].default_value = 0.00010
    nt.links.new(noise.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    mats["CHARCOAL"] = m

    # 2. Inner dark anodized core / servo housings
    m, _, bsdf = _new("ORB_INNER_DARK")
    bsdf.inputs["Base Color"].default_value = CMF_LINEAR["INNER_DARK"]
    bsdf.inputs["Metallic"].default_value = 0.35
    bsdf.inputs["Roughness"].default_value = 0.42
    mats["INNER"] = m

    # 3. Satin warm brushed titanium (#9B958C)
    m, _, bsdf = _new("ORB_WARM_TITANIUM")
    bsdf.inputs["Base Color"].default_value = CMF_LINEAR["WARM_TITANIUM"]
    bsdf.inputs["Metallic"].default_value = 0.88
    bsdf.inputs["Roughness"].default_value = 0.27
    mats["TITANIUM"] = m

    # 4. Dark smoked equatorial optical slit glass
    m, _, bsdf = _new("ORB_SMOKED_OPTIC")
    bsdf.inputs["Base Color"].default_value = CMF_LINEAR["SMOKED_OPTICAL"]
    bsdf.inputs["Metallic"].default_value = 0.15
    bsdf.inputs["Roughness"].default_value = 0.08
    if "Coat Weight" in bsdf.inputs:
        bsdf.inputs["Coat Weight"].default_value = 0.85
        bsdf.inputs["Coat Roughness"].default_value = 0.05
    mats["OPTIC"] = m

    # 5. Whisper-thin warm amber status hairline (subtle restrained emissive)
    m, _, bsdf = _new("ORB_AMBER_HAIRLINE")
    bsdf.inputs["Base Color"].default_value = CMF_LINEAR["AMBER_GLOW"]
    if "Emission Color" in bsdf.inputs:
        bsdf.inputs["Emission Color"].default_value = CMF_LINEAR["AMBER_GLOW"]
        bsdf.inputs["Emission Strength"].default_value = 4.2
    bsdf.inputs["Roughness"].default_value = 0.15
    mats["AMBER"] = m

    # 6. ONE tiny restrained cinnabar wrist datum dot (#D9381E)
    m, _, bsdf = _new("ORB_CINNABAR_DOT")
    bsdf.inputs["Base Color"].default_value = CMF_LINEAR["CINNABAR_DOT"]
    bsdf.inputs["Metallic"].default_value = 0.0
    bsdf.inputs["Roughness"].default_value = 0.24
    mats["CINNABAR"] = m

    # 7. Sleek dark-smoked architectural glass target cylinder (smooth clearcoat reflection, zero EEVEE refraction grain!)
    m, _, bsdf = _new("ORB_SMOKED_GLASS")
    bsdf.inputs["Base Color"].default_value = _srgb_hex("#2D343E")
    bsdf.inputs["Metallic"].default_value = 0.42
    bsdf.inputs["Roughness"].default_value = 0.08
    if "Coat Weight" in bsdf.inputs:
        bsdf.inputs["Coat Weight"].default_value = 1.0
        bsdf.inputs["Coat Roughness"].default_value = 0.04
    mats["GLASS"] = m

    # 8. Dark honed slate desk surface
    m, nt, bsdf = _new("ORB_SLATE_DESK")
    bsdf.inputs["Base Color"].default_value = CMF_LINEAR["SLATE_DESK"]
    bsdf.inputs["Metallic"].default_value = 0.0
    bsdf.inputs["Roughness"].default_value = 0.56
    bsdf.inputs["Specular IOR Level"].default_value = 0.18
    tc = nt.nodes.new("ShaderNodeTexCoord")
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 22.0
    noise.inputs["Detail"].default_value = 6.0
    nt.links.new(tc.outputs["Object"], noise.inputs["Vector"])
    mr = nt.nodes.new("ShaderNodeMapRange")
    mr.inputs["To Min"].default_value = 0.50
    mr.inputs["To Max"].default_value = 0.66
    nt.links.new(noise.outputs["Fac"], mr.inputs["Value"])
    nt.links.new(mr.outputs["Result"], bsdf.inputs["Roughness"])
    mats["FLOOR"] = m

    return mats


def add_studio_sweep(floor_mat: Any, z_floor_m: float, scale: float = 2.4) -> Any:
    import bmesh
    import bpy

    mesh = bpy.data.meshes.new("StudioSweep")
    obj = bpy.data.objects.new("StudioSweep", mesh)
    bpy.context.collection.objects.link(obj)
    bm = bmesh.new()
    w = scale * 1.9
    prof = [(-1.3 * scale, z_floor_m), (0.55 * scale, z_floor_m)]
    rc = 0.45 * scale
    for k in range(1, 15):
        a = (math.pi / 2.0) * (k / 14.0)
        prof.append((0.55 * scale + rc * math.sin(a), z_floor_m + rc * (1.0 - math.cos(a))))
    prof.append((0.55 * scale + rc, z_floor_m + rc + 1.0 * scale))
    rows = [(bm.verts.new((-w, y, z)), bm.verts.new((w, y, z))) for y, z in prof]
    for i in range(len(rows) - 1):
        bm.faces.new((rows[i][0], rows[i][1], rows[i + 1][1], rows[i + 1][0]))
    bm.to_mesh(mesh)
    bm.free()
    for p in mesh.polygons:
        p.use_smooth = True
    obj.data.materials.append(floor_mat)
    return obj


def _aim(obj: Any, target: tuple[float, float, float]) -> None:
    from mathutils import Vector

    obj.rotation_euler = (Vector(target) - obj.location).to_track_quat("-Z", "Y").to_euler()


def _sph(center: tuple[float, float, float], dist: float, az_deg: float, el_deg: float) -> tuple[float, float, float]:
    az, el = math.radians(az_deg), math.radians(el_deg)
    h = dist * math.cos(el)
    return (center[0] + h * math.sin(az), center[1] - h * math.cos(az), center[2] + dist * math.sin(el))


def setup_studio_lights(center: tuple[float, float, float], radius: float) -> None:
    import bpy

    r = max(0.08, radius)
    rig = [
        ("Key_Warm", -42.0, 36.0, 4.4, 3.2, 2.2, (1.00, 0.96, 0.91), 94.0, 24.0),
        ("Rim_Cool", 136.0, 24.0, 4.2, 3.0, 1.4, (0.86, 0.93, 1.00), 86.0, 28.0),
        ("Fill_Soft", 58.0, 28.0, 4.8, 3.4, 2.2, (0.94, 0.96, 1.00), 108.0, 13.0),
        ("Top_Strip", 172.0, 74.0, 4.8, 3.4, 1.3, (0.98, 0.98, 1.00), 96.0, 10.0),
    ]
    for name, az, el, dm, sx, sy, col, spread, e1m in rig:
        dist = r * dm
        ldata = bpy.data.lights.new(name=name, type="AREA")
        ldata.shape = "RECTANGLE"
        ldata.size = r * sx
        ldata.size_y = r * sy
        ldata.energy = e1m * (dist ** 2)
        ldata.color = col
        if hasattr(ldata, "spread"):
            ldata.spread = math.radians(spread)
        lobj = bpy.data.objects.new(name=name, object_data=ldata)
        bpy.context.collection.objects.link(lobj)
        lobj.location = _sph(center, dist, az, el)
        _aim(lobj, center)


def setup_framed_camera(
    objs: list[Any],
    *,
    azim_deg: float,
    elev_deg: float,
    lens_mm: float = 72.0,
    margin: float = 1.34,
    z_shift_frac: float = 0.0,
) -> tuple[tuple[float, float, float], float]:
    import bpy
    from mathutils import Vector

    bpy.context.view_layer.update()
    pts = [o.matrix_world @ Vector(c) for o in objs for c in o.bound_box]
    lo = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
    hi = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
    center = 0.5 * (lo + hi)
    radius = max((p - center).length for p in pts)
    center.z += radius * z_shift_frac

    cam_dir = Vector(_sph((0.0, 0.0, 0.0), 1.0, azim_deg, elev_deg)).normalized()
    right = Vector((0.0, 0.0, 1.0)).cross(cam_dir).normalized()
    up = cam_dir.cross(right).normalized()

    scene = bpy.context.scene
    sw = 36.0
    sh = sw / (scene.render.resolution_x / float(scene.render.resolution_y))
    thx = (sw * 0.5) / lens_mm
    thy = (sh * 0.5) / lens_mm

    dist = 0.25
    for p in pts:
        v = p - center
        dist = max(dist, v.dot(cam_dir) + abs(v.dot(right)) * margin / thx, v.dot(cam_dir) + abs(v.dot(up)) * margin / thy)

    cdata = bpy.data.cameras.new("OrbCam")
    cdata.lens = lens_mm
    cdata.sensor_width = sw
    cdata.clip_start = 0.005
    cdata.clip_end = 30.0
    cdata.dof.use_dof = False
    cobj = bpy.data.objects.new("OrbCam", cdata)
    bpy.context.collection.objects.link(cobj)
    cobj.location = center + cam_dir * dist
    _aim(cobj, (center.x, center.y, center.z))
    scene.camera = cobj
    return ((center.x, center.y, center.z), radius)


# ---------------------------------------------------------------------------
# Exact STL Importer & RWC-ORB S1 Assembly Builder (in Master Sphere Coords!)
# ---------------------------------------------------------------------------

def _import_stl_raw_m(stl_path: Path, name: str, mat: Any, split_deg: float = 36.0) -> Any:
    import bpy

    bpy.ops.wm.stl_import(filepath=str(stl_path), global_scale=1.0)
    obj = bpy.context.active_object
    obj.name = name
    for v in obj.data.vertices:
        v.co *= 0.001
    obj.scale = (1.0, 1.0, 1.0)
    obj.data.update()
    obj.data.materials.clear()
    obj.data.materials.append(mat)
    for p in obj.data.polygons:
        p.use_smooth = True
    mod = obj.modifiers.new(name="EdgeSplit", type="EDGE_SPLIT")
    mod.use_edge_angle = True
    mod.split_angle = math.radians(split_deg)
    mod.use_edge_sharp = False
    return obj


def _make_revolve_mesh(name: str, prof_rz_mm: list[tuple[float, float]], segs: int, mat: Any) -> Any:
    import bmesh
    import bpy

    mesh = bpy.data.meshes.new(f"{name}_Mesh")
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    obj.data.materials.append(mat)
    bm = bmesh.new()
    rings = []
    for rad_mm, z_mm in prof_rz_mm:
        r, z = rad_mm * 0.001, z_mm * 0.001
        if r < 1e-6:
            rings.append([bm.verts.new((0.0, 0.0, z))])
        else:
            rings.append([
                bm.verts.new((r * math.cos(2 * math.pi * i / segs), r * math.sin(2 * math.pi * i / segs), z))
                for i in range(segs)
            ])
    for k in range(len(rings) - 1):
        r0, r1 = rings[k], rings[k + 1]
        if len(r0) == 1 and len(r1) > 1:
            for i in range(segs):
                bm.faces.new((r0[0], r1[(i + 1) % segs], r1[i]))
        elif len(r0) > 1 and len(r1) == 1:
            for i in range(segs):
                bm.faces.new((r0[i], r0[(i + 1) % segs], r1[0]))
        else:
            for i in range(segs):
                j = (i + 1) % segs
                bm.faces.new((r0[i], r0[j], r1[j], r1[i]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(mesh)
    bm.free()
    for p in mesh.polygons:
        p.use_smooth = True
    obj.modifiers.new(name="EdgeSplit", type="EDGE_SPLIT").split_angle = math.radians(38.0)
    return obj


def _build_curved_optical_slit(mats: dict[str, Any]) -> list[Any]:
    """Build recessed dark-smoked optical slit + whisper-thin warm amber hairline on front -Y equator."""
    import bmesh
    import bpy

    objs = []

    def _arc_strip(name: str, r_mm: float, z0_mm: float, z1_mm: float, half_deg: float, thick_mm: float, mat: Any):
        mesh = bpy.data.meshes.new(f"{name}_Mesh")
        obj = bpy.data.objects.new(name, mesh)
        bpy.context.collection.objects.link(obj)
        obj.data.materials.append(mat)
        bm = bmesh.new()
        n = 36
        r_out = r_mm * 0.001
        r_in = (r_mm - thick_mm) * 0.001
        z0, z1 = z0_mm * 0.001, z1_mm * 0.001
        a0 = -math.pi / 2.0 - math.radians(half_deg)
        a1 = -math.pi / 2.0 + math.radians(half_deg)
        cols = []
        for k in range(n + 1):
            a = a0 + (a1 - a0) * (k / n)
            ca, sa = math.cos(a), math.sin(a)
            cols.append((
                bm.verts.new((r_out * ca, r_out * sa, z0)),
                bm.verts.new((r_out * ca, r_out * sa, z1)),
                bm.verts.new((r_in * ca, r_in * sa, z1)),
                bm.verts.new((r_in * ca, r_in * sa, z0)),
            ))
        for k in range(n):
            c0, c1 = cols[k], cols[k + 1]
            for j in range(4):
                jn = (j + 1) % 4
                bm.faces.new((c0[j], c1[j], c1[jn], c0[jn]))
        bm.faces.new(cols[0][::-1])
        bm.faces.new(cols[-1])
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bm.to_mesh(mesh)
        bm.free()
        for p in mesh.polygons:
            p.use_smooth = True
        return obj

    # Dark smoked curved visor band seated cleanly inside equatorial optical bezel (Z = -8.4..-1.2 mm)
    objs.append(_arc_strip("Optical_Visor", 99.1, -8.3, -1.3, 40.0, 1.4, mats["OPTIC"]))
    # ONE whisper-thin restrained warm amber hairline (0.85 mm tall x +/- 18 deg front arc!)
    objs.append(_arc_strip("Amber_Hairline", 99.35, -5.2, -4.35, 17.5, 0.5, mats["AMBER"]))
    return objs


def _build_side_titanium_pivot_caps(mats: dict[str, Any]) -> list[Any]:
    """Build flush Ø57.4 mm satin warm-titanium circular side pivot caps with recessed hinge groove."""
    objs = []
    rc = PIVOT_CAP_R_MM  # 28.68 mm
    # Machined titanium disc profile (z = 0 at X = 95.8 mm, domed smoothly out to R=100 sphere curvature!)
    prof = [
        (0.0, -2.0),
        (rc - 0.4, -2.0),
        (rc - 0.4, 0.4),
        (rc - 2.0, 1.8),
        (rc - 7.0, 2.7),
        (rc - 7.6, 2.0),
        (rc - 9.0, 2.0),
        (rc - 9.5, 2.8),
        (12.0, 3.6),
        (4.0, 4.0),
        (0.0, 4.1),
    ]
    for sgn, suffix in ((-1.0, "L"), (1.0, "R")):
        cap = _make_revolve_mesh(f"Titanium_Pivot_Cap_{suffix}", prof, 64, mats["TITANIUM"])
        cap.rotation_euler = (0.0, math.radians(90.0 * sgn), 0.0)
        cap.location = (sgn * PIVOT_CAP_X_MM * 0.001, 0.0, 0.0)
        objs.append(cap)
    return objs


def _build_smooth_wrist_and_gen2_claw(
    mats: dict[str, Any],
    wrist_xyz_mm: tuple[float, float, float],
    q_wr_abs_deg: float,
    include_claw: bool,
) -> list[Any]:
    """Build smooth sculpted capsule wrist dock (with ONE tiny cinnabar dot) & tapered Gen 2 claw."""
    import bmesh
    import bpy
    from mathutils import Matrix

    objs: list[Any] = []
    root = bpy.data.objects.new("Wrist_Group", None)
    bpy.context.collection.objects.link(root)
    root.location = (wrist_xyz_mm[0] * 0.001, wrist_xyz_mm[1] * 0.001, wrist_xyz_mm[2] * 0.001)
    # q_wr_abs_deg = 90 -> claw extends horizontally along -Y!
    root.rotation_euler = (math.radians(q_wr_abs_deg - 90.0), 0.0, 0.0)

    # 1. Warm titanium 25T wrist axle & collar spanning cleanly into Link 2 wrist boss (X = -22..+12 mm)
    collar = _make_revolve_mesh(
        "Wrist_Ti_Collar",
        [(0.0, -21.5), (10.5, -21.5), (11.2, -20.5), (11.2, 11.0), (10.5, 12.0), (0.0, 12.0)],
        48,
        mats["TITANIUM"],
    )
    collar.rotation_euler = (0.0, math.radians(90.0), 0.0)
    collar.parent = root
    objs.append(collar)

    # 2. Smooth rounded capsule wrist dock (matching redesigned hardware/organ-compiler)
    bpy.ops.mesh.primitive_cube_add(size=1.0)
    dock = bpy.context.active_object
    dock.name = "ORB_Wrist_Dock"
    dock.scale = (0.034, 0.032, 0.011)
    dock.location = (0.0, -0.006, 0.0)
    bpy.ops.object.transform_apply(scale=True)
    bev = dock.modifiers.new(name="Bevel", type="BEVEL")
    bev.width = 0.0038
    bev.segments = 4
    dock.data.materials.append(mats["CHARCOAL"])
    for p in dock.data.polygons:
        p.use_smooth = True
    dock.parent = root
    objs.append(dock)

    # 3. ONE tiny restrained cinnabar-red alignment dot (#D9381E) on +X smooth latch datum!
    dot = _make_revolve_mesh(
        "Wrist_Cinnabar_Dot",
        [(0.0, 0.0), (1.15, 0.0), (1.15, 0.25), (0.8, 0.36), (0.0, 0.40)],
        24,
        mats["CINNABAR"],
    )
    dot.location = (0.0145, -0.0165, 0.0054)
    dot.parent = root
    objs.append(dot)

    if include_claw:
        # 4. Smooth continuously tapered scalloped Gen 2 crescent jaw (R2-05 spirit!)
        mesh = bpy.data.meshes.new("ORB_Gen2_Claw_Mesh")
        claw = bpy.data.objects.new("ORB_Gen2_Claw", mesh)
        bpy.context.collection.objects.link(claw)
        claw.data.materials.append(mats["CHARCOAL"])
        bm = bmesh.new()
        n_seg = 96
        r_tip = 33.5
        ridge_d = 1.15
        r_in_base = r_tip + ridge_d
        cy = -21.8 - r_in_base  # -56.45 mm forward from wrist
        a0, a1 = math.radians(90.0 - 112.0), math.radians(90.0 + 112.0)
        z_levels = [(-6.0, 0.4), (-5.5, 0.0), (4.6, 0.0), (5.5, 0.55), (6.0, 1.35)]
        rings = []
        for z_mm, ins in z_levels:
            out_r, in_r = [], []
            for i in range(n_seg + 1):
                s = i / n_seg
                u = abs(2.0 * s - 1.0)
                a = a0 + (a1 - a0) * s
                w = 2.6 + 2.6 * ((0.5 * (1.0 + math.cos(math.pi * u))) ** 1.15)
                env = 1.0 if u < 0.86 else (0.5 * (1.0 + math.cos(math.pi * (u - 0.86) / 0.10)) if u < 0.96 else 0.0)
                wave = env * ridge_d * 0.5 * (1.0 + math.cos(2.0 * math.pi * 18.0 * ((s - 0.5) / 0.88)))
                ri = (r_in_base - wave + ins) * 0.001
                ro = (r_in_base + w - ins) * 0.001
                out_r.append(bm.verts.new((ro * math.cos(a), (cy * 0.001) + ro * math.sin(a), z_mm * 0.001)))
                in_r.append(bm.verts.new((ri * math.cos(a), (cy * 0.001) + ri * math.sin(a), z_mm * 0.001)))
            rings.append(out_r + list(reversed(in_r)))
        rlen = len(rings[0])
        for k in range(len(rings) - 1):
            for i in range(rlen):
                j = (i + 1) % rlen
                bm.faces.new((rings[k][i], rings[k][j], rings[k + 1][j], rings[k + 1][i]))
        for i in range(n_seg):
            bm.faces.new((rings[0][i], rings[0][rlen - 1 - i], rings[0][rlen - 2 - i], rings[0][i + 1]))
            bm.faces.new((rings[-1][i], rings[-1][i + 1], rings[-1][rlen - 2 - i], rings[-1][rlen - 1 - i]))
        # Smooth beveled neck bridge from wrist dock into crescent crown
        neck_ret = bmesh.ops.create_cube(
            bm, size=1.0, matrix=Matrix.Translation((0.0, -0.019, 0.0)) @ Matrix.Diagonal((0.012, 0.014, 0.010, 1.0))
        )
        neck_edges = list({e for v in neck_ret["verts"] for e in v.link_edges})
        bmesh.ops.bevel(bm, geom=neck_edges, offset=0.0018, segments=3, affect="EDGES", clamp_overlap=True)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bm.to_mesh(mesh)
        bm.free()
        for p in mesh.polygons:
            p.use_smooth = True
        claw.modifiers.new(name="EdgeSplit", type="EDGE_SPLIT").split_angle = math.radians(38.0)
        claw.parent = root
        objs.append(claw)

    return objs


def build_orb_scene_pose(
    mats: dict[str, Any],
    *,
    shell_open_deg: float,
    q_sh_deg: float,
    q_el_abs_deg: float,
    q_wr_abs_deg: float,
    include_arm: bool,
    include_claw: bool,
    include_glass: bool,
) -> list[Any]:
    """Assemble exact 1:1 printable RWC-ORB S1 STLs + reference hardware at a given pose."""
    import bpy

    subjects: list[Any] = []

    # 1. Lower base hemisphere STL transformed from print origin -> exact sphere coordinates!
    #    In orb_s1.py: print has bbox [-95.8..+95.8, -99.7..+99.7, 0..84.8] shifted to [0..191.6, 0..199.4, 0..84.8].
    #    Mirror Z & shift so flat equator sits at Z = -0.6 mm and desk foot sits at Z = -85.4 mm!
    base = _import_stl_raw_m(STL_DIR / "orb_base_hemisphere.stl", "ORB_Base_Hemisphere", mats["CHARCOAL"])
    xs = [v.co.x for v in base.data.vertices]
    ys = [v.co.y for v in base.data.vertices]
    cx, cy = 0.5 * (min(xs) + max(xs)), 0.5 * (min(ys) + max(ys))
    for v in base.data.vertices:
        v.co.x -= cx
        v.co.y -= cy
        v.co.z = -v.co.z - SEAM_HALF_MM * 0.001
    base.data.flip_normals()
    base.data.update()
    subjects.append(base)

    # Dark inner base floor deck + optical slit + whisper warm amber hairline
    subjects.extend(_build_curved_optical_slit(mats))
    subjects.extend(_build_side_titanium_pivot_caps(mats))

    # 2. Twin symmetric upper clamshell petals (`orb_shell_petal.stl` x2) rotating around side pivots!
    for side, sgn in (("Right", 1.0), ("Left", -1.0)):
        pivot = bpy.data.objects.new(f"Petal_Pivot_{side}", None)
        bpy.context.collection.objects.link(pivot)
        pivot.location = (sgn * PIVOT_PIN_X_MM * 0.001, 0.0, PIVOT_PIN_Z_MM * 0.001)
        pivot.rotation_euler = (0.0, math.radians(sgn * shell_open_deg), 0.0)

        petal = _import_stl_raw_m(STL_DIR / "orb_shell_petal.stl", f"ORB_Petal_{side}", mats["CHARCOAL"])
        # Print STL has: X_p in [0..99.4] (= z_sphere - 0.6), Y_p in [0..199.95] (= y_sphere + 99.975), Z_p in [0..95.2] (= x_sphere - 0.6)
        yp_vals = [v.co.y for v in petal.data.vertices]
        yp_mid = 0.5 * (min(yp_vals) + max(yp_vals))
        for v in petal.data.vertices:
            xp, yp, zp = v.co.x, v.co.y - yp_mid, v.co.z
            x_sph = sgn * (zp + SEAM_HALF_MM * 0.001)
            y_sph = yp
            z_sph = xp + SEAM_HALF_MM * 0.001
            # Express directly in pivot-local coords!
            v.co.x = x_sph - sgn * PIVOT_PIN_X_MM * 0.001
            v.co.y = y_sph
            v.co.z = z_sph - PIVOT_PIN_Z_MM * 0.001
        if sgn < 0:
            petal.data.flip_normals()
        petal.data.update()
        petal.parent = pivot
        subjects.append(petal)

    if include_arm:
        # 3. Internal yaw turret deck & warm-titanium joint drums
        turret = _make_revolve_mesh(
            "Yaw_Turret",
            [(0.0, -52.0), (42.0, -52.0), (42.0, -43.0), (36.0, -39.0), (0.0, -39.0)],
            48,
            mats["INNER"],
        )
        subjects.append(turret)

        sx, sy, sz = SHOULDER_XYZ_MM
        a1, a2 = math.radians(q_sh_deg), math.radians(q_el_abs_deg)
        p_el = (sx, sy - L1_MM * math.sin(a1), sz + L1_MM * math.cos(a1))
        p_wr = (sx, p_el[1] - L2_MM * math.sin(a2), p_el[2] + L2_MM * math.cos(a2))

        # Satin warm-titanium rotary joint drums spanning cleanly across clevis offsets!
        for jname, jpos, jrad, x_lo, x_hi in (
            ("Shoulder_Drum", SHOULDER_XYZ_MM, 14.5, -16.0, 22.0),
            ("Elbow_Drum", p_el, 13.0, -21.5, 22.0),
        ):
            drum = _make_revolve_mesh(
                jname,
                [(0.0, x_lo), (jrad - 1.2, x_lo), (jrad, x_lo + 1.2), (jrad, x_hi - 1.2), (jrad - 1.2, x_hi), (0.0, x_hi)],
                48,
                mats["TITANIUM"],
            )
            drum.rotation_euler = (0.0, math.radians(90.0), 0.0)
            drum.location = (jpos[0] * 0.001, jpos[1] * 0.001, jpos[2] * 0.001)
            subjects.append(drum)

        # Real printed orb_arm_link1.stl placed at exact shoulder pose!
        link1 = _import_stl_raw_m(STL_DIR / "orb_arm_link1.stl", "ORB_Arm_Link1", mats["CHARCOAL"])
        y1_vals = [v.co.y for v in link1.data.vertices]
        y1_mid = 0.5 * (min(y1_vals) + max(y1_vals))
        r0_l1 = 12.5 * 0.001  # Shoulder hole center sits at x_stl = +12.5 mm!
        for v in link1.data.vertices:
            lx = v.co.x - r0_l1
            ly = v.co.y - y1_mid
            lz = v.co.z - (LINK1_THICK_MM * 0.5) * 0.001
            # Map link axis +X -> +Z, width +Y -> +Y, thickness +Z -> -X
            v.co.x = -lz + 0.0185
            v.co.y = ly
            v.co.z = lx
        link1.data.update()
        link1.location = (sx * 0.001, sy * 0.001, sz * 0.001)
        link1.rotation_euler = (math.radians(q_sh_deg), 0.0, 0.0)
        subjects.append(link1)

        # Real printed orb_arm_link2.stl placed at exact elbow pose!
        link2 = _import_stl_raw_m(STL_DIR / "orb_arm_link2.stl", "ORB_Arm_Link2", mats["CHARCOAL"])
        y2_vals = [v.co.y for v in link2.data.vertices]
        y2_mid = 0.5 * (min(y2_vals) + max(y2_vals))
        r0_l2 = 11.0 * 0.001  # Elbow hole center sits at x_stl = +11.0 mm!
        for v in link2.data.vertices:
            lx = v.co.x - r0_l2
            ly = v.co.y - y2_mid
            lz = v.co.z - (LINK2_THICK_MM * 0.5) * 0.001
            v.co.x = -lz - 0.0180
            v.co.y = ly
            v.co.z = lx
        link2.data.update()
        link2.location = (p_el[0] * 0.001, p_el[1] * 0.001, p_el[2] * 0.001)
        link2.rotation_euler = (math.radians(q_el_abs_deg), 0.0, 0.0)
        subjects.append(link2)

        subjects.extend(_build_smooth_wrist_and_gen2_claw(mats, p_wr, q_wr_abs_deg, include_claw))

        if include_glass:
            # Sleek dark-smoked glass cylinder resting calmly on desk right inside Gen 2 crescent cradle!
            glass_y = p_wr[1] - 78.25  # Exact center of smooth Gen 2 crescent!
            glass_prof = [
                (0.0, 0.0),
                (31.0, 0.0),
                (33.0, 2.0),
                (33.0, 118.0),
                (31.5, 120.0),
                (29.8, 119.5),
                (29.2, 12.0),
                (0.0, 12.0),
            ]
            glass = _make_revolve_mesh("Target_Smoked_Glass", glass_prof, 64, mats["GLASS"])
            glass.location = (0.0, glass_y * 0.001, DESK_Z_MM * 0.001)
            subjects.append(glass)

    return subjects


# ---------------------------------------------------------------------------
# Subtle Gallery Footer Stamp via PIL
# ---------------------------------------------------------------------------

def stamp_clean_footer(
    img_path: Path,
    left_label: str,
    right_label: str = "CAD Render · Unprinted",
    python_exe: str = "/opt/homebrew/bin/python3.12",
) -> None:
    script = r"""
import sys
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

path, left_txt, right_txt = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
im = Image.open(path).convert("RGBA")
w, h = im.size
overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
draw = ImageDraw.Draw(overlay)

def load_font(sz):
    for fp in ("/System/Library/Fonts/Supplemental/Arial.ttf", "/System/Library/Fonts/HelveticaNeue.ttc"):
        if Path(fp).is_file():
            try:
                return ImageFont.truetype(fp, sz)
            except Exception:
                pass
    return ImageFont.load_default()

f_main = load_font(max(17, int(h * 0.0165)))
bar_h = int(h * 0.054)
for y in range(h - bar_h, h):
    alpha = int(165 * ((y - (h - bar_h)) / max(1, bar_h)))
    draw.line([(0, y), (w, y)], fill=(10, 12, 16, alpha))

margin = int(w * 0.024)
rule_y = h - int(bar_h * 0.76)
draw.line([(margin, rule_y), (w - margin, rule_y)], fill=(155, 149, 140, 62), width=1)
ty = rule_y + int(bar_h * 0.22)
draw.text((margin, ty), left_txt, font=f_main, fill=(210, 214, 220, 215))

rb = draw.textbbox((0, 0), right_txt, font=f_main)
rw = rb[2] - rb[0]
dot_r = max(3, int(h * 0.0032))
dot_cx = w - margin - rw - int(w * 0.011)
dot_cy = ty + int((rb[3] - rb[1]) * 0.56)
draw.ellipse([(dot_cx - dot_r, dot_cy - dot_r), (dot_cx + dot_r, dot_cy + dot_r)], fill=(217, 56, 30, 235))
draw.text((w - margin - rw, ty), right_txt, font=f_main, fill=(234, 237, 242, 232))

Image.alpha_composite(im, overlay).convert("RGB").save(path, quality=94, optimize=True)
"""
    subprocess.run([python_exe, "-B", "-c", script, str(img_path), left_label, right_label], check=True)


# ---------------------------------------------------------------------------
# Three Iconic Architectural Views
# ---------------------------------------------------------------------------

def render_closed_sphere(samples: int, python_exe: str) -> None:
    import bpy

    reset_scene(samples, 1920, 1200)
    mats = build_materials()
    add_studio_sweep(mats["FLOOR"], DESK_Z_MM * 0.001, scale=2.4)
    subjects = build_orb_scene_pose(
        mats,
        shell_open_deg=0.0,
        q_sh_deg=-6.0,
        q_el_abs_deg=140.0,
        q_wr_abs_deg=130.0,
        include_arm=False,
        include_claw=False,
        include_glass=False,
    )
    center, radius = setup_framed_camera(subjects, azim_deg=34.0, elev_deg=18.0, lens_mm=82.0, margin=1.42)
    setup_studio_lights(center, radius)
    out = RENDERS_DIR / "orb_closed_sphere.jpg"
    RENDERS_DIR.mkdir(parents=True, exist_ok=True)
    bpy.context.scene.render.filepath = str(out)
    bpy.ops.render.render(write_still=True)
    stamp_clean_footer(
        out,
        "RWC-ORB S1 · CLOSED Ø200 mm VOLCANIC-CHARCOAL SPHERE · 1.2 mm SEAM · 0.00 g SUPPORT",
        "CAD Render · Unprinted",
        python_exe=python_exe,
    )


def render_unfolding_mid(samples: int, python_exe: str) -> None:
    import bpy

    reset_scene(samples, 1920, 1200)
    mats = build_materials()
    add_studio_sweep(mats["FLOOR"], DESK_Z_MM * 0.001, scale=2.6)
    subjects = build_orb_scene_pose(
        mats,
        shell_open_deg=76.0,
        q_sh_deg=12.0,
        q_el_abs_deg=76.0,
        q_wr_abs_deg=86.0,
        include_arm=True,
        include_claw=True,
        include_glass=False,
    )
    center, radius = setup_framed_camera(subjects, azim_deg=44.0, elev_deg=24.0, lens_mm=72.0, margin=1.34)
    setup_studio_lights(center, radius)
    out = RENDERS_DIR / "orb_unfolding_mid.jpg"
    bpy.context.scene.render.filepath = str(out)
    bpy.ops.render.render(write_still=True)
    stamp_clean_footer(
        out,
        "RWC-ORB S1 · MID-UNFOLD (t = 0.55) · CLAMSHELL PETALS PARTING · 5-DOF STS3215 ARM",
        "CAD Render · Unprinted",
        python_exe=python_exe,
    )


def render_open_active(samples: int, python_exe: str) -> None:
    import bpy

    reset_scene(samples, 1920, 1200)
    mats = build_materials()
    add_studio_sweep(mats["FLOOR"], DESK_Z_MM * 0.001, scale=2.8)
    subjects = build_orb_scene_pose(
        mats,
        shell_open_deg=115.0,
        q_sh_deg=52.0,
        q_el_abs_deg=92.0,
        q_wr_abs_deg=90.0,
        include_arm=True,
        include_claw=True,
        include_glass=True,
    )
    center, radius = setup_framed_camera(subjects, azim_deg=54.0, elev_deg=22.0, lens_mm=70.0, margin=1.30)
    setup_studio_lights(center, radius)
    out = RENDERS_DIR / "orb_open_active.jpg"
    bpy.context.scene.render.filepath = str(out)
    bpy.ops.render.render(write_still=True)
    stamp_clean_footer(
        out,
        "RWC-ORB S1 · ACTIVE REACH (232.5 mm) · ORGAN-COMPILER GEN 2 CLAW · 23.1% STALL · SF_tip 2.52",
        "CAD Render · Unprinted",
        python_exe=python_exe,
    )


def main() -> int:
    args = parse_args()
    if args.only in ("all", "closed"):
        render_closed_sphere(args.samples, args.python312)
    if args.only in ("all", "mid"):
        render_unfolding_mid(args.samples, args.python312)
    if args.only in ("all", "open"):
        render_open_active(args.samples, args.python312)
    print("ORB_STUDIO_RENDER_COMPLETE")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
