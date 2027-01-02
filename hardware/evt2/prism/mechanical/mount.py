"""Prism OLED 14747 bench fixture. Orthogonal coordinates in mm. No vendor CAD embedded."""

from pathlib import Path
from itertools import product
import trimesh as tm
from manifold3d import Manifold as S

folder = Path(__file__).resolve().parent


def box(x, y, z, length, w, h):
    return S.cube((length, w, h)).translate((x, y, z))


def hole(x, y, d, h=7):
    return S.cylinder(h, d / 2, circular_segments=64).translate((x, y, -1))


def drill(a, xy, d):
    for x, y in xy:
        a -= hole(x, y, d)
    return a


def slot(x, y, w, length):
    q = (length - w) / 2
    return hole(x, y - q, w) + hole(x, y + q, w) + box(x - w / 2, y - q, -1, w, 2 * q, 7)


# Layout y increases from the USB rear toward the audience. Reflect once when exporting to Z-up CAD.
center = 42.0
frame = list(product([7, 77], repeat=2))
board = list(product([19, 65], repeat=2))
ox, oy = center - 22.25, center - 15.725
top = [(ox + x, oy + 2.50) for x in (2.5, 42.0)]
bottom = [(ox + x, oy + 34.70) for x in (2.5, 42.0)]
base = drill(drill(box(0, 0, 0, 84, 84, 3), frame, 3.5), board, 2.95)
# Sleeve sits on the base, around the smaller shelf. Open USB notch and high vent on each flank.
wall = box(0, 0, 0, 84, 84, 51) - box(2.2, 2.2, -1, 79.6, 79.6, 53)
wall -= box(31, -1, -1, 22, 5, 17)
for x in (-1, 80.5):
    for y in (17, 22, 27, 32, 37, 42):
        wall -= box(x, y, 21, 5, 2.3, 9)
tray = drill(drill(box(3, 3, 0, 78, 78, 3), frame, 3.5), top, 2.5)
for x, y in bottom:
    tray -= slot(x, y, 2.5, 3.4)
tray -= box(66.0, 28, -1, 12, 33, 5)
# Optional pass-through farther toward the front for a longer cable.
tray -= box(28, 67, -1, 30, 8, 5)
lcd = drill(box(3, 3, 0, 78, 78, 3), frame, 3.5)
# 15867 drawing gives mounting pitch but does not dimension the active center.
# Independent slotted shelf, centered 1.8 mm to the left as an initial alignment.
for x, y in product((20.2, 60.2), (29, 55)):
    lcd -= hole(x - 2.2, y, 3.8) + hole(x + 2.2, y, 3.8) + box(x - 2.2, y - 1.9, -1, 4.4, 3.8, 7)
lcd -= box(66, 28, -1, 12, 33, 5)
lcd -= box(28, 67, -1, 30, 8, 5)
aperture = 23.6
pocket = 25.9
cover = drill(box(0, 0, 0, 84, 84, 2), frame, 3.5)
cover += box(26, 26, 2, 32, 32, 4) - box(center - pocket / 2, center - pocket / 2, 1, pocket, pocket, 6)
cover -= box(center - aperture / 2, center - aperture / 2, -1, aperture, aperture, 8)
pieces = [("01-base", base, 0), ("02-sleeve", wall, 3), ("03-oled-tray", tray, 38), ("04-prism-seat", cover, 54)]
report = []
scene = tm.Scene()
stack = []


def mesh(solid):
    data = solid.to_mesh()
    m = tm.Trimesh(vertices=data.vert_properties[:, :3], faces=data.tri_verts, process=True)
    m.apply_transform([[1, 0, 0, 0], [0, -1, 0, 84], [0, 0, 1, 0], [0, 0, 0, 1]])
    assert m.is_volume and m.is_watertight and m.body_count == 1
    return m


def insert(name, s, color):
    m = mesh(s)
    m.visual.face_colors = color
    scene.add_geometry(m, node_name=name, geom_name=name)


for (name, s, z), color in zip(pieces, ([47, 53, 69, 255], [44, 51, 64, 150], [48, 57, 71, 255], [35, 42, 55, 255])):
    part = mesh(s)
    dest = folder / (name + ".stl")
    part.export(dest)
    back = tm.load_mesh(dest, process=True)
    assert back.is_volume and back.is_watertight and back.body_count == 1
    report.append(f"{name} mm {part.extents.round(2).tolist()}   watertight, one body, volume {part.volume:.2f} mm3")
    item = s.translate((0, 0, z))
    stack.append(item)
    insert(name, item, color)
for x, y in frame:
    for start, h in [(3, 35), (41, 13)]:
        item = S.cylinder(h, 3, circular_segments=32).translate((x, y, start))
        stack.append(item)
        insert(f"post-{x}-{y}-{start}", item, [163, 146, 94, 255])
# Bounding boxes, no promise of clearance for cables, plugs, antenna, headers or screw heads.
for name, s, color in [
    ("pcb-envelope", box(15, 15, 9, 54, 54, 1.6), [39, 126, 112, 255]),
    ("oled-envelope", box(ox, oy, 49, 44.5, 37, 1.6), [41, 100, 112, 255]),
    ("oled-glass", box(ox + 5.3, oy + 0.2, 50.6, 33.9, 34, 1.9), [20, 28, 31, 255]),
    ("ph2", box(ox + 35.787, oy + 9.407, 43.4, 8.763, 18.186, 5.6), [224, 220, 209, 255]),
    ("cube-envelope", box(29.3, 29.3, 56, 25.4, 25.4, 25.4), [154, 217, 231, 115]),
]:
    stack.append(s)
    insert(name, s, color)
for i, s in enumerate(stack):
    for t in stack[i + 1 :]:
        assert (s ^ t).volume() < 0.0001
alt = folder / "03-alt-lcd-tray.stl"
mesh(lcd).export(alt)
check = tm.load_mesh(alt, process=True)
assert check.is_volume and check.is_watertight and check.body_count == 1
report.append("Optional 15867 shelf: watertight, one body. Center estimate, requires fitting.")
scene.export(folder / "Prism-fixture.glb")
report.append(
    "No overlap among four printed solids, eight main supports and five nominal envelopes. No physical fit test."
)
report.append(
    f"Center 42,42. OLED origin {ox:.3f},{oy:.3f}, upper holes {top}, lower slots {bottom}. Y increases towards audience."
)
(folder / "fit-check.txt").write_text("\n".join(report) + "\n")
