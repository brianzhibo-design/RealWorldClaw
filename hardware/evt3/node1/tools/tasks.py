"""Compute connected copper islands on both outer layers, then form routing tasks between them."""

from collections import defaultdict
from shapely.geometry import Point, box, LineString
import shapely
import math
from pathlib import Path

B = Path("build")
shapes = defaultdict(list)
for line in (B / "router.in").read_text().splitlines():
    op, n, *a = line.split()
    if n == "-" or n.startswith("unconnected-"):
        continue
    if op == "p":
        ref = a.pop(0)
        both, x, y, w, h, roundp = map(float, a)
        shape = Point(x, y).buffer(w / 2) if roundp else box(x - w / 2, y - h / 2, x + w / 2, y + h / 2)
        pin = (x, y, ref)
    elif op == "v":
        x, y, w = map(float, a)
        shape = Point(x, y).buffer(w / 2)
        both = 1
        pin = None
    else:
        w, x, y, x1, y1, layer = map(float, a)
        both = 0
        shape = LineString([(x, y), (x1, y1)]).buffer(w / 2)
        pin = None
    shapes[n].append((shape, 3 if both else (1 if op == "p" or not layer else 2), pin))
out = open(B / "tasks", "w")


def job(n, a, b, mode):
    print(n, mode, a[0], a[1], b[0], b[1], a[2], b[2], file=out)


for n, items in shapes.items():
    size = len(items)
    parent = list(range(size))

    def find(i):
        while i != parent[i]:
            i = parent[i]
        return i

    geom = [it[0] for it in items]
    for i, j in zip(*shapely.STRtree(geom).query(geom, predicate="intersects")):
        if i < j and items[i][1] & items[j][1]:
            parent[find(i)] = find(j)
    groups = defaultdict(list)
    holes = set()
    for i, (_, ls, pin) in enumerate(items):
        if pin:
            groups[find(i)].append(pin)
        if ls == 3:
            holes.add(find(i))
    if n in ["GND", "+3V3", "+5V", "+3V8"]:
        for i, ps in groups.items():
            if i in holes:
                continue
            for a in ps:
                if len(ps) > 1 and a[2].startswith(("R1", "TP1", "L1")) and a[0] < 56:
                    continue
                job(n, a, a, 1)
        continue
    edges = []
    for i, ps in groups.items():
        for j, qs in groups.items():
            if i >= j:
                continue
            dist, a, b = min((math.dist(a[:2], b[:2]), a, b) for a in ps for b in qs)
            edges.append((dist, i, j, a, b))
    for dist, i, j, a, b in sorted(edges):
        if find(i) != find(j):
            job(n, a, b, 0)
            parent[find(i)] = find(j)
out.close()
