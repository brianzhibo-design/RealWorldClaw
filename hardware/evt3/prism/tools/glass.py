"""Blender 5.x CPU render of the fixture and ideal front-face ray tracing.
Invoke with tools/glass.sh. All dimensions are in millimetres. No measured
transmission, dispersion, ghosts, surface defects or camera response.
"""

import bpy
from mathutils import Vector
import subprocess
import os
from pathlib import Path
import numpy as np

project = Path(__file__).resolve().parents[1]
work = project / "build"
os.chdir(project)
test = os.getenv("LUMA_TEST")
N = 480 if test else 800
bpy.ops.wm.read_factory_settings(use_empty=True)
s = bpy.context.scene
s.render.engine = "CYCLES"
s.cycles.samples = 8 if test else 64
s.cycles.max_bounces = 12
s.cycles.transmission_bounces = 10
s.cycles.glossy_bounces = 8
s.cycles.transparent_max_bounces = 8
s.cycles.use_denoising = True
s.cycles.sample_clamp_indirect = 4.0
s.render.resolution_x = s.render.resolution_y = N
s.render.resolution_percentage = 100
s.view_settings.view_transform = "Standard"
s.world = bpy.data.worlds.new("Night studio")
s.world.use_nodes = True
wn = s.world.node_tree


def link(t, a, b):
    t.links.new(a, b)


def new(t, key):
    return t.nodes.new("ShaderNode" + key)


def env():
    uv = new(wn, "TexCoord")
    dot = new(wn, "VectorMath")
    dot.operation = "DOT_PRODUCT"
    dot.inputs[1].default_value = (2.35, 0.72, 2.95)
    link(wn, uv.outputs["Normal"], dot.inputs[0])
    ramp = new(wn, "ValToRGB")
    c = ramp.color_ramp
    c.interpolation = "B_SPLINE"
    c.elements[0].color = (0.009, 0.014, 0.028, 1)
    c.elements[1].color = (0.012, 0.018, 0.033, 1)
    for x, rgb in [(0.28, (0.025, 0.074, 0.131)), (0.51, (0.011, 0.025, 0.060)), (0.76, (0.033, 0.021, 0.048))]:
        c.elements.new(x).color = (*rgb, 1)
    link(wn, dot.outputs[1], ramp.inputs[0])
    link(wn, ramp.outputs[0], wn.nodes.get("Background").inputs[0])


env()


def material(label):
    m = bpy.data.materials.new(label)
    m.use_nodes = True
    t = m.node_tree
    t.nodes.clear()
    return m, t, new(t, "OutputMaterial")


def plastic(label, rgb, rough, metal=0.0):
    m, t, out = material(label)
    sh = new(t, "BsdfPrincipled")
    sh.inputs["Base Color"].default_value = (*rgb, 1)
    sh.inputs["Roughness"].default_value = rough
    sh.inputs["Metallic"].default_value = metal
    link(t, sh.outputs[0], out.inputs[0])
    return m


def glass():
    m, t, out = material("Clear glass")
    g = new(t, "BsdfGlass")
    g.inputs["Color"].default_value = (0.961, 0.992, 1, 1)
    g.inputs["IOR"].default_value = 1.52
    g.inputs["Roughness"].default_value = 0.0
    link(t, g.outputs[0], out.inputs[0])
    return m


def film():
    m, t, out = material("Ideal splitter")
    mix = new(t, "MixShader")
    mix.inputs[0].default_value = 0.50
    g = new(t, "BsdfAnisotropic")
    g.inputs["Roughness"].default_value = 0.0
    link(t, g.outputs[0], mix.inputs[1])
    link(t, new(t, "BsdfTransparent").outputs[0], mix.inputs[2])
    link(t, mix.outputs[0], out.inputs[0])
    return m


def edge(obj, w):
    bevel = obj.modifiers.new("Micro bevel", "BEVEL")
    bevel.width = w
    bevel.segments = 6
    bevel.limit_method = "ANGLE"
    bevel.harden_normals = True
    obj.modifiers.new("Polish", "WEIGHTED_NORMAL")


def box(name, loc, dims, m, w=0.0):
    bpy.ops.mesh.primitive_cube_add(size=1, location=loc)
    o = bpy.context.object
    o.name = name
    o.dimensions = dims
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    o.data.materials.append(m)
    if w:
        edge(o, w)
    return o


def plane(name, pts, m):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(pts, [], [[0, 1, 2, 3]])
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    s.collection.objects.link(obj)
    obj.data.materials.append(m)
    return obj


base = plastic("Charcoal", (0.009, 0.012, 0.019), 0.36, 0.21)
bpy.ops.wm.stl_import(filepath=str(project / "mechanical/04-prism-seat.stl"))
o = bpy.context.object
o.location = (-42, -42, 54)
o.data.materials.append(base)
edge(o, 0.19)
bpy.ops.wm.stl_import(filepath=str(project / "mechanical/02-sleeve.stl"))
o = bpy.context.object
o.location = (-42, -42, 3)
o.data.materials.append(base)
edge(o, 0.1)
box("OLED", (0, 0, 51.55), (33.9, 34, 1.9), plastic("Dark panel", (0.0005, 0.0009, 0.0016), 0.24))
box("Optical cube", (0, 0, 68.7), (25.4, 25.4, 25.4), glass(), 0.35)
a = 12.44
plane("Diagonal coating", [(-a, -a, 68.7 + a), (a, -a, 68.7 + a), (a, a, 68.7 - a), (-a, a, 68.7 - a)], film())


def face(obj, to):
    obj.rotation_euler = (Vector(to) - obj.location).to_track_quat("-Z", "Y").to_euler()


def light(loc, wh, power, color, aim=(0, 0, 68.7)):
    bpy.ops.object.light_add(type="AREA", location=loc)
    o = bpy.context.object
    o.data.shape = "RECTANGLE"
    o.data.size, o.data.size_y = wh
    o.data.energy = power * 3.8
    o.data.color = color
    face(o, aim)


light((-47, -15, 77), (3, 51), 950, (0.37, 0.82, 1.0))
light((51, -17, 73), (4, 46), 1250, (0.78, 0.65, 1.0))
light((6, 29, 113), (35, 3), 1800, (0.95, 0.99, 1.0))
light((-51, 24, 85), (22, 38), 2350, (0.18, 0.62, 1.0))
light((34, 37, 88), (23, 31), 1360, (1.0, 0.50, 0.34))
light((-9, -64, 118), (46, 26), 2000, (0.73, 0.86, 1.0))


def backdrop():
    m, t, out = material("Studio sweep")
    emission = new(t, "Emission")
    uv = new(t, "TexCoord")
    dot = new(t, "VectorMath")
    dot.operation = "DOT_PRODUCT"
    dot.inputs[1].default_value = (0.54, 0, 0.65)
    link(t, uv.outputs["Generated"], dot.inputs[0])
    ramp = new(t, "ValToRGB")
    c = ramp.color_ramp
    c.interpolation = "B_SPLINE"
    c.elements[0].color = (0.025, 0.013, 0.053, 1)
    c.elements[1].color = (0.007, 0.022, 0.07, 1)
    for x, rgb in [
        (0.28, (0.052, 0.018, 0.017)),
        (0.46, (0.011, 0.007, 0.019)),
        (0.60, (0.002, 0.004, 0.012)),
        (0.75, (0.022, 0.092, 0.161)),
        (0.90, (0.014, 0.058, 0.118)),
    ]:
        c.elements.new(x).color = (*rgb, 1)
    link(t, dot.outputs[1], ramp.inputs[0])
    link(t, ramp.outputs[0], emission.inputs["Color"])
    link(t, emission.outputs[0], out.inputs[0])
    box("Backdrop", (-10, 92, 58), (88, 0.1, 88), m)


backdrop()


def strip(loc, w, h, rgb, power):
    m, t, out = material("Softbox")
    e = new(t, "Emission")
    e.inputs[0].default_value = (*rgb, 1)
    e.inputs[1].default_value = power
    link(t, e.outputs[0], out.inputs[0])
    o = box("Silk", loc, (w, h, 0.05), m)
    face(o, (0, 0, 68.7))
    o.visible_camera = False
    o.visible_diffuse = False
    o.visible_shadow = False


strip((-69, -40, 65), 13, 90, (0.36, 0.78, 1.0), 12)
strip((54, -41, 61), 10, 45, (0.68, 0.78, 1.0), 9)
strip((14, -47, 114), 70, 16, (0.29, 0.72, 1.0), 13)
strip((-41, 45, 67), 14, 88, (0.18, 0.8, 1.0), 7)
strip((31, 39, 72), 5, 53, (1.0, 0.41, 0.25), 4)
strip((-11, 70, 88.8), 52, 6, (0.32, 0.75, 1.0), 3.8)
strip((62, -35, 60), 10, 59, (0.79, 0.81, 1.0), 7)
eye = (19, -182, 88.8)
target = (0, 0, 68.8)
bpy.ops.object.camera_add(location=eye)
cam = bpy.context.object
face(cam, target)
cam.data.lens = 157
cam.data.sensor_width = 36
cam.data.sensor_fit = "HORIZONTAL"
s.camera = cam
s.render.image_settings.file_format = "OPEN_EXR"
s.render.image_settings.color_depth = "32"
s.render.filepath = str(work / "studio.exr")
bpy.ops.render.render(write_still=True)
img = bpy.data.images.load(s.render.filepath, check_existing=False)
raw = np.empty(N * N * 4, dtype=np.float32)
img.pixels.foreach_get(raw)
studio = raw.reshape((N, N, 4))[::-1, :, :3].copy()
np.save(work / "studio.npy", studio)

# Trace backward through the front face and unfold the 45 degree reflection.
# In the unfolded cube, the bottom face lies 25.4 mm behind the front.
# dz in the glass points along -y below the diagonal coating.
i, j = np.meshgrid(np.arange(N, dtype=np.float32) + 0.5, np.arange(N, dtype=np.float32) + 0.5)
q = cam.data.sensor_width / (N * cam.data.lens)
dir_local = np.stack([(i - N * 0.5) * q, (N * 0.5 - j) * q, -np.ones_like(i)], axis=-1)
r = dir_local @ np.array(cam.matrix_world.to_3x3(), dtype=np.float32).T
r /= np.sqrt(np.sum(r * r, axis=2))[:, :, None]
dx, dy, dz = r.transpose(2, 0, 1)
ix = eye[0] + (-12.7 - eye[1]) * dx / dy
iz = eye[2] + (-12.7 - eye[1]) * dz / dy
inside_y = np.sqrt(1.52**2 - dx * dx - dz * dz)
bx = ix + 25.4 * dx / inside_y
by = 68.7 - iz - 25.4 * dz / inside_y
# The 4 mm lip and 23.6 mm aperture can obscure different portions of the image.
mask = (np.abs(ix) < 12.35) & (iz < 81.05) & (iz - (16 - 12.7) * dz / dy > 60)
for drop in (0.0, 2.0):
    mask &= (np.abs(bx + drop * dx / dy) < 11.8) & (np.abs(by - drop * dz / dy) < 11.8)
u = 63.5 + (bx + 3.5 * dx / dy) * 128 / 26.855
v = 63.5 + (by - 3.5 * dz / dy) * 128 / 26.855
mask &= (u >= 0) & (u < 127) & (v >= 0) & (v < 127)
x = u[mask]
y = v[mask]
x0 = x.astype(int)
y0 = y.astype(int)
fx = (x - x0).astype("f")[:, None]
fy = (y - y0).astype("f")[:, None]


def channel(plane):
    a = plane[y0, x0] * (1 - fx) + plane[y0, x0 + 1] * fx
    b = plane[y0 + 1, x0] * (1 - fx) + plane[y0 + 1, x0 + 1] * fx
    return a * (1 - fy) + b * fy


def blur(im):
    # Two scales of optical scatter, computed on the emitter plane.
    for stride in (1, 2, 4):
        for axis in (1, 0):
            im = 0.5 * im + 0.25 * (np.roll(im, stride, axis) + np.roll(im, -stride, axis))
    return im


def frame(pix):
    linear = (pix / np.float32(255.0)) ** 2.2
    scene = studio.copy()
    # Artistic exposure. Nominal 50% split, two uncoated face transmissions.
    emission = linear * 0.945 + blur(linear) * 0.055
    scene[mask] += channel(emission) * (2.04 * 0.50 * 0.96**2)
    scene = np.clip(scene, 0.0, 1.0)
    return ((scene ** (1 / 2.2)) * 255 + 0.5).astype("uint8")


data = np.memmap(work / "panel.rgb", dtype="uint8", mode="r", shape=(80, 128, 128, 3))
active = data.max(axis=(0, 3))
visible = np.zeros((128, 128), dtype=bool)
visible[np.rint(y).astype(int), np.rint(x).astype(int)] = True
for threshold in (8, 32, 96):
    hits = active >= threshold
    print("Visible emitting pixel centres at threshold", threshold, (hits & visible).sum(), "/", hits.sum())
if test:
    (work / "test.rgb").write_bytes(frame(data[17]).tobytes())
else:
    args = [
        "ffmpeg",
        "-loglevel",
        "error",
        "-y",
        "-f",
        "rawvideo",
        "-pixel_format",
        "rgb24",
        "-video_size",
        f"{N}x{N}",
        "-framerate",
        "10",
        "-i",
        "-",
        "-vf",
        "scale=720:720:flags=lanczos:out_color_matrix=bt709,format=yuv420p",
        "-c:v",
        "libx264",
        "-crf",
        "14",
        "-preset",
        "fast",
        "-colorspace",
        "bt709",
        "-color_primaries",
        "bt709",
        "-color_trc",
        "bt709",
        "-movflags",
        "+faststart",
        "output/Prism-glass-sim.mp4",
    ]
    with subprocess.Popen(args, stdin=subprocess.PIPE) as proc:
        for pixel in data:
            proc.stdin.write(frame(pixel).tobytes())
        proc.stdin.close()
        if proc.wait():
            raise RuntimeError("ffmpeg export failed")
