#!/usr/bin/env python3
"""Screen Node-1's +3V8 and one GND plane for DC voltage drop.

Input is a *filled* KiCad 10 PCB. This is a 2D sheet model between via lands.
It excludes plated barrels, top traces, pads, solder, contact resistance,
transient currents and copper temperature rise. See docs/power.md.
Requires Python 3, numpy, scipy and shapely >= 2.0.
"""

from pathlib import Path
import argparse
import re

import numpy as np
from scipy.ndimage import label
from scipy.sparse import coo_matrix
from scipy.sparse.linalg import spsolve
import shapely


# Via coordinates and cropped calculation windows in mm, for this layout only.
# Contacts are equipotential circles inside the 0.55 mm via lands.
PATHS = (
    (
        "+3V8",
        "In3.Cu",
        (39, 0, 165, 40),
        ((46.4, 7), (49.8, 7), (53.1, 7), (49.8, 4.5)),  # C114..C117
        ((154.5, 33.8), (154.5, 32.7)),
    ),  # U300.42, .43
    (
        "GND",
        "In1.Cu",
        (21, 0, 165, 41),
        ((33.1, 9.6), (33.6, 10.8)),  # U101.4, C111.2
        ((154.5, 34.9), (154.5, 36)),
    ),  # U300.41, .40
)


def filled_copper(board, net, layer):
    """Read generated KiCad 10 zone contours. Repair hole bridges with buffer(0)."""
    polys = []
    for block in board.split("\n\t(zone\n")[1:]:
        block = block.split("\n\t)")[0]
        if f'(net "{net}")' not in block:
            continue
        for filled in block.split("(filled_polygon")[1:]:
            if f'(layer "{layer}")' not in filled:
                continue
            xy = re.findall(r"\(xy ([0-9.-]+) ([0-9.-]+)\)", filled)
            if not xy:
                raise ValueError("Unexpected KiCad zone format")
            polys.append(shapely.Polygon(np.array(xy, dtype=float)).buffer(0))
    if not polys:
        raise ValueError(f"No filled polygons for {net} on {layer}")
    plane = shapely.union_all(polys)
    shapely.prepare(plane)
    return plane


def verify_vias(board, net, positions):
    actual = set()
    for block in board.split("\n\t(via\n")[1:]:
        block = block.split("\n\t)")[0]
        if f'(net "{net}")' in block and "(size 0.55)" in block:
            at = re.search(r"\(at ([0-9.-]+) ([0-9.-]+)\)", block)
            actual.add(tuple(map(float, at.groups())))
    absent = set(positions) - actual
    if absent:
        raise ValueError(f"Layout changed. Recheck {net} via positions: {absent}")


def squares(plane, box, source, sink, step):
    """Solve a unit sheet with 1 V and 0 V at the two via groups."""
    x = np.arange(box[0], box[2], step)[None, :]
    y = np.arange(box[1], box[3], step)[:, None]
    inside = shapely.contains_xy(plane, x, y)
    labels, _ = label(inside)
    contacts = []
    component = None
    for group in (source, sink):
        contact = np.zeros_like(inside)
        for x0, y0 in group:
            pad = ((x - x0) ** 2 + (y - y0) ** 2 < 0.25**2) & inside
            ids = np.unique(labels[pad])
            if len(ids) != 1 or (component is not None and component != ids[0]):
                raise ValueError(f"Missing or disconnected contact at {(x0, y0)}")
            component = ids[0]
            contact |= pad
        contacts.append(contact)
    src, dst = contacts
    inside = labels == component
    n = inside.sum()
    index = np.zeros_like(inside, dtype=int)
    index[inside] = np.arange(n)
    horizontal = inside[:, :-1] & inside[:, 1:]
    vertical = inside[:-1, :] & inside[1:, :]
    i = np.r_[index[:, :-1][horizontal], index[:-1, :][vertical]]
    j = np.r_[index[:, 1:][horizontal], index[1:, :][vertical]]
    # The conductance of each square edge is unity. Exposed edges are insulated.
    w = np.ones(len(i))
    matrix = coo_matrix((np.r_[w, w, -w, -w], (np.r_[i, j, i, j], np.r_[i, j, j, i])), shape=(n, n)).tocsr()
    v = np.zeros(n)
    v[index[src]] = 1.0
    free = np.ones(n, dtype=bool)
    free[index[src | dst]] = False
    v[free] = spsolve(matrix[free, :][:, free], -(matrix @ v)[free])
    current = matrix @ v
    feed = current[index[src]].sum()
    if not np.isclose(feed, -current[index[dst]].sum(), rtol=1e-6):
        raise ValueError("Current conservation check failed")
    return 1.0 / feed


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pcb", type=Path, default=Path(__file__).resolve().parents[1] / "eda" / "Node1.kicad_pcb")
    parser.add_argument("--copper-um", type=float, default=18.0)
    parser.add_argument("--amps", type=float, default=3.0)
    args = parser.parse_args()
    if args.copper_um <= 0 or args.amps < 0:
        parser.error("Invalid copper thickness or current")
    board = args.pcb.read_text()
    total = 0.0
    for net, layer, box, source, sink in PATHS:
        verify_vias(board, net, source + sink)
        shape = filled_copper(board, net, layer)
        for h in (0.20, 0.15, 0.10) if net == "+3V8" else (0.20, 0.15):
            sq = squares(shape, box, source, sink, h)
            # rho at 20 C = 1.724e-8 ohm m, converted to milliohms per square.
            resistance = sq * 17.24 / args.copper_um
            print(f"{net:5} {layer}  {h:.2f} mm   {sq:.3f} squares   {resistance:.3f} mOhm")
        total += resistance
    print(f"Planes only: {total:.3f} mOhm, {total * args.amps:.2f} mV at {args.amps:g} A")
