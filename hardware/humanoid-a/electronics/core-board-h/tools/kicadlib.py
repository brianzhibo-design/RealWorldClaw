"""Load KiCad library symbols and compute schematic pin geometry (stdlib only).

Adapted from hardware/core-board/tools/kicadlib.py. Does not require a local
KiCad installation: standard symbols are read verbatim from the embedded
lib_symbols inside hardware/core-board/*.kicad_sch, and project-local symbols
are read from lib/RWC_Core_H.kicad_sym.
"""
import copy
import glob
import math
import os
import re

from sexp import Sym, find, find_all, parse

_file_cache = {}
_embedded_cache = {}


def _load_tree(path):
    apath = os.path.abspath(path)
    if apath not in _file_cache:
        with open(apath, encoding="utf-8") as f:
            _file_cache[apath] = parse(f.read())
    return _file_cache[apath]


class Pin:
    """Single symbol pin in library coordinates (Y up)."""

    def __init__(self, number, name, etype, x, y, angle, length, hidden, unit):
        self.number = number
        self.name = name
        self.etype = etype
        self.x = x
        self.y = y
        self.angle = angle
        self.length = length
        self.hidden = hidden
        self.unit = unit

    def __repr__(self):
        return "Pin(%s %s %s @%g,%g a%d)" % (
            self.number, self.name, self.etype, self.x, self.y, self.angle
        )


class LibSymbol:
    """A flattened library symbol ready to embed in a schematic."""

    def __init__(self, lib_id, node):
        self.lib_id = lib_id
        self.node = node
        self.name = lib_id.split(":", 1)[1] if ":" in lib_id else lib_id
        self.is_power = find(node, "power") is not None
        self.pins = {}
        self.props = {}
        for p in find_all(node, "property"):
            at = find(p, "at")
            self.props[p[1]] = (
                p[2],
                float(at[1]) if at else 0.0,
                float(at[2]) if at else 0.0,
                float(at[3]) if (at and len(at) > 3) else 0.0,
            )
        xs, ys = [], []
        for sub in find_all(node, "symbol"):
            m = re.match(r".*_(\d+)_(\d+)$", sub[1])
            unit = int(m.group(1)) if m else 0
            style = int(m.group(2)) if m else 1
            if style == 2:
                continue
            for g in sub[2:]:
                if not isinstance(g, list) or not g:
                    continue
                if g[0] == "pin":
                    at = find(g, "at")
                    ln = find(g, "length")
                    nm = find(g, "name")
                    num = find(g, "number")
                    hidden = any(
                        isinstance(h, list) and h[0] == "hide" and (len(h) == 1 or h[1] == "yes")
                        for h in g
                    ) or Sym("hide") in g
                    pin = Pin(
                        num[1], nm[1], str(g[1]),
                        float(at[1]), float(at[2]), int(float(at[3])),
                        float(ln[1]), hidden, unit,
                    )
                    self.pins.setdefault(num[1], pin)
                elif g[0] == "rectangle":
                    s, e = find(g, "start"), find(g, "end")
                    xs += [float(s[1]), float(e[1])]
                    ys += [float(s[2]), float(e[2])]
                elif g[0] in ("polyline", "bezier"):
                    for xy in find_all(find(g, "pts"), "xy"):
                        xs.append(float(xy[1]))
                        ys.append(float(xy[2]))
                elif g[0] == "circle":
                    c = find(g, "center")
                    r = float(find(g, "radius")[1])
                    xs += [float(c[1]) - r, float(c[1]) + r]
                    ys += [float(c[2]) - r, float(c[2]) + r]
                elif g[0] == "arc":
                    for k in ("start", "mid", "end"):
                        pnt = find(g, k)
                        if pnt:
                            xs.append(float(pnt[1]))
                            ys.append(float(pnt[2]))
        if xs:
            self.body = (min(xs), min(ys), max(xs), max(ys))
        else:
            self.body = (-1.27, -1.27, 1.27, 1.27)

    def pin_end_inner(self, pin):
        """Point where the pin meets the body (lib coordinates)."""
        a = math.radians(pin.angle)
        return pin.x + pin.length * math.cos(a), pin.y + pin.length * math.sin(a)


def load_embedded_from_dir(core_board_dir):
    """Collect embedded lib_symbols from all .kicad_sch files in core_board_dir."""
    key = os.path.abspath(core_board_dir)
    if key not in _embedded_cache:
        found = {}
        for path in sorted(glob.glob(os.path.join(key, "*.kicad_sch"))):
            tree = _load_tree(path)
            ls = find(tree, "lib_symbols")
            if not ls:
                continue
            for sym in find_all(ls, "symbol"):
                found.setdefault(sym[1], sym)
        _embedded_cache[key] = found
    return _embedded_cache[key]


def load_from_embedded(core_board_dir, lib_id):
    """Return a deep-copied LibSymbol from hardware/core-board embedded libs."""
    found = load_embedded_from_dir(core_board_dir)
    if lib_id not in found:
        raise KeyError("embedded symbol %s not found in %s" % (lib_id, core_board_dir))
    return LibSymbol(lib_id, copy.deepcopy(found[lib_id]))


def load_from_sym_lib(lib_path, lib_name, sym_name):
    """Return a LibSymbol from a .kicad_sym file as lib_name:sym_name."""
    tree = _load_tree(lib_path)
    for sym in find_all(tree, "symbol"):
        if sym[1] == sym_name:
            node = copy.deepcopy(sym)
            node[1] = "%s:%s" % (lib_name, sym_name)
            return LibSymbol(node[1], node)
    raise KeyError("symbol %s not found in %s" % (sym_name, lib_path))


def load_lib_symbols_from_sch(tree):
    """Return dict lib_id -> LibSymbol for all embedded lib_symbols in a parsed sheet."""
    ls = find(tree, "lib_symbols")
    out = {}
    if not ls:
        return out
    for sym in find_all(ls, "symbol"):
        out[sym[1]] = LibSymbol(sym[1], sym)
    return out


def transform(lx, ly, x, y, rot, mirror=None):
    """Library point (Y up) -> schematic point (Y down) for a symbol at (x, y)."""
    if mirror == "y":
        lx = -lx
    elif mirror == "x":
        ly = -ly
    r = math.radians(rot)
    c, s = round(math.cos(r)), round(math.sin(r))
    rx = lx * c - ly * s
    ry = lx * s + ly * c
    return round(x + rx, 4), round(y - ry, 4)


def dir_angle(angle, rot, mirror=None):
    """Pin angle (lib, degrees) -> unit vector pointing toward body (Y down)."""
    a = math.radians(angle)
    dx, dy = round(math.cos(a)), round(math.sin(a))
    if mirror == "y":
        dx = -dx
    elif mirror == "x":
        dy = -dy
    r = math.radians(rot)
    c, s = round(math.cos(r)), round(math.sin(r))
    rx = dx * c - dy * s
    ry = dx * s + dy * c
    return rx, -ry
