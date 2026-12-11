"""Load KiCad library symbols, flatten derived symbols and compute pin geometry."""
import copy
import math
import os
import re

from sexp import Sym, find, find_all, parse

KICAD_SYMBOL_DIR = os.environ.get(
    "KICAD10_SYMBOL_DIR",
    "/Volumes/KiCad/KiCad/KiCad.app/Contents/SharedSupport/symbols")

_lib_cache = {}


def _load_lib(path):
    if path not in _lib_cache:
        with open(path, encoding="utf-8") as f:
            _lib_cache[path] = parse(f.read())
    return _lib_cache[path]


def _symbols_by_name(lib):
    return {x[1]: x for x in find_all(lib, "symbol")}


class Pin:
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
        return "Pin(%s %s %s @%g,%g a%d)" % (self.number, self.name, self.etype, self.x, self.y, self.angle)


class LibSymbol:
    """A flattened library symbol ready to embed in a schematic."""

    def __init__(self, lib_id, node):
        self.lib_id = lib_id
        self.node = node
        self.name = lib_id.split(":", 1)[1]
        self.is_power = find(node, "power") is not None
        self.pins = {}
        self.props = {}
        for p in find_all(node, "property"):
            at = find(p, "at")
            self.props[p[1]] = (p[2], float(at[1]), float(at[2]), float(at[3]) if len(at) > 3 else 0.0)
        xs, ys = [], []
        for sub in find_all(node, "symbol"):
            m = re.match(r".*_(\d+)_(\d+)$", sub[1])
            unit = int(m.group(1)) if m else 0
            style = int(m.group(2)) if m else 1
            if style == 2:
                continue
            for g in sub[2:]:
                if not isinstance(g, list):
                    continue
                if g[0] == "pin":
                    at = find(g, "at")
                    ln = find(g, "length")
                    nm = find(g, "name")
                    num = find(g, "number")
                    hidden = any(isinstance(h, list) and h[0] == "hide" and (len(h) == 1 or h[1] == "yes") for h in g) or Sym("hide") in g
                    pin = Pin(num[1], nm[1], str(g[1]), float(at[1]), float(at[2]), int(float(at[3])),
                              float(ln[1]), hidden, unit)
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


def _rename_units(node, old, new):
    for sub in find_all(node, "symbol"):
        if sub[1].startswith(old + "_"):
            sub[1] = new + sub[1][len(old):]


def load_symbol(lib_name, sym_name, lib_path=None):
    """Return LibSymbol with lib_id lib_name:sym_name, flattening 'extends'."""
    path = lib_path or os.path.join(KICAD_SYMBOL_DIR, lib_name + ".kicad_sym")
    lib = _load_lib(path)
    syms = _symbols_by_name(lib)
    if sym_name not in syms:
        raise KeyError("%s not in %s" % (sym_name, path))
    node = syms[sym_name]
    ext = find(node, "extends")
    if ext is not None:
        parent = copy.deepcopy(syms[ext[1]])
        if find(parent, "extends") is not None:
            raise ValueError("nested extends not supported: " + sym_name)
        _rename_units(parent, ext[1], sym_name)
        child_props = {p[1]: p for p in find_all(node, "property")}
        out = []
        for item in parent:
            if isinstance(item, list) and item and item[0] == "property" and item[1] in child_props:
                out.append(copy.deepcopy(child_props.pop(item[1])))
            else:
                out.append(item)
        # insert remaining child-only properties before first unit sub-symbol
        idx = next(i for i, x in enumerate(out) if isinstance(x, list) and x and x[0] == "symbol")
        for p in child_props.values():
            out.insert(idx, copy.deepcopy(p))
            idx += 1
        node = out
    else:
        node = copy.deepcopy(node)
    node[1] = lib_name + ":" + sym_name
    # drop library-only bits that eeschema does not keep in schematics
    node = [x for x in node if not (isinstance(x, list) and x and x[0] == "extends")]
    return LibSymbol(lib_name + ":" + sym_name, node)


def transform(lx, ly, x, y, rot, mirror=None):
    """Library point (Y up) -> schematic point (Y down) for a symbol at (x, y).

    rot is the schematic 'at' angle in degrees (counter-clockwise on screen).
    mirror: None, 'x' (flip vertically) or 'y' (flip horizontally); applied
    before rotation, as eeschema does.
    """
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
    """Pin angle (lib, degrees) -> screen direction vector after placement.

    Returned vector points from the connection point toward the body, in
    schematic coordinates (Y down)."""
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
