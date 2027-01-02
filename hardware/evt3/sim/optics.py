"""Aperture, assembly and room-light sensitivities. No measured material data."""

from itertools import product
from pathlib import Path
import math
import json
import trimesh

base = Path(__file__).resolve().parents[1] / "prism/mechanical"
meshes = {}
for f in sorted(base.glob("*.stl")):
    m = trimesh.load_mesh(f)
    assert m.is_volume and m.is_watertight and m.is_winding_consistent
    meshes[f.stem] = [round(float(x), 3) for x in m.extents]
assert len(meshes) == 5 and meshes["04-prism-seat"] == [84, 84, 6]
assert meshes["03-alt-lcd-tray"] == meshes["03-oled-tray"] == [78, 78, 3]


def visible(angle, tilt, n, span, shift, bias):
    # Reverse the front face refraction used by the Blender fixture.
    a, b = map(lambda d: math.tan(math.radians(d)), [angle, tilt])
    q = math.sqrt(n * n + (n * n - 1) * (a * a + b * b))
    hits = 0
    for i, j in product(range(41), repeat=2):
        x, z = (i - 20) * span / 40 + shift, (j - 20) * span / 40 + shift + bias
        bx = x - 3.5 * a
        by = -z + 3.5 * b
        ix = bx - 25.4 * a / q
        iz = 68.7 - by - 25.4 * b / q
        if abs(ix) >= 12.35 or iz >= 81.05 or iz - 3.3 * b <= 60:
            continue
        if all(abs(bx + d * a) < 11.8 and abs(by - d * b) < 11.8 for d in (0, 2)):
            hits += 1
    return hits / 1681


records = {}
for panel, pitch, before, after, bias in [("OLED", 26.855 / 128, 108, 88, 7), ("LCD", 23.4 / 240, 224, 188, 15)]:
    for name, width, dy in [("original", before, 0), ("adjusted", after, bias)]:
        rows = {}
        for a, t in product((0, 10, 20, 30), (-10, 0, 10)):
            v = [
                visible(a, t, n, width * pitch, off, dy * pitch)
                for n, off in product((1.48, 1.52, 1.56), (-0.5 - pitch, 0, 0.5 + pitch))
            ]
            rows[f"{a}/{t}"] = [round(min(v), 3), round(max(v), 3)]
        records[panel + "_" + name] = rows
    assert records[panel + "_adjusted"]["0/0"][0] == 1
light = []
for lux, ratio, reflect, black in product((50, 300, 1000), (0.3, 0.5, 0.7), (0.02, 0.08), (0.1, 3.0)):
    ambient = lux * reflect / math.pi
    background = ambient + black * ratio
    light.append((lux, (ambient + 250 * ratio) / background))
contrast = {
    lux_level: [round(f(y for x, y in light if x == lux_level), 2) for f in (min, max)] for lux_level in (50, 300, 1000)
}
# Independent tolerances on seat ID and optical block, in mm.
clearances = [(25.9 + seat - 25.4 - cube) / 2 for seat, cube in product((-0.25, 0.25), (-0.15, 0.15))]
assert min(clearances) > 0
print(
    json.dumps(
        dict(
            closed_meshes_mm=meshes,
            side_clearance_mm=[round(x, 3) for x in sorted(clearances)],
            aperture_fraction_by_yaw_pitch=records,
            ray_cases=432,
            rays=432 * 41**2,
            ambient_contrast=contrast,
            light_cases=len(light),
        ),
        indent=2,
    )
)
