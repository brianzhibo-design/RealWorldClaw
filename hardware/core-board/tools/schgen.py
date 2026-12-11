"""Small schematic builder that writes KiCad 10 .kicad_sch files.

Coordinates are millimetres, Y pointing down, on a 1.27 mm grid.
"""
import uuid as _uuid

from kicadlib import dir_angle, transform
from sexp import Sym, dump

S = Sym
FONT = 1.27
NS = _uuid.UUID("6f1d3a4e-6a0b-4c55-9f5c-2d0a7e1c0b01")


def snap(v):
    return round(round(v / 1.27) * 1.27, 4)


def eff(size=FONT, justify=None, hide=False, bold=False):
    font = [S("font"), [S("size"), S(str(size)), S(str(size))]]
    if bold:
        font.append([S("bold"), S("yes")])
    e = [S("effects"), font]
    words = [j for j in (justify or "").split() if j != "center"]
    if words:
        e.append([S("justify")] + [S(j) for j in words])
    if hide:
        e.append([S("hide"), S("yes")])
    return e


def num(v):
    v = round(float(v), 4)
    if v == int(v):
        return S(str(int(v)))
    return S(("%.4f" % v).rstrip("0").rstrip("."))


def _char_w(ch):
    """Advance of one stroke-font glyph in units of text size (measured from KiCad 10 PDF output)."""
    o = ord(ch)
    if 0x2E80 <= o <= 0x9FFF or 0xF900 <= o <= 0xFAFF or 0xFF00 <= o <= 0xFFEF or 0x3000 <= o <= 0x303F:
        return 1.47
    if ch in "WMmw":
        return 1.13
    if ch in "il.,:;!|'I":
        return 0.5
    if ch == " ":
        return 0.76
    if ch.islower():
        return 0.82
    return 0.95


def text_width(s, size=FONT):
    """Approximate rendered width of KiCad stroke-font text in mm (calibrated against kicad-cli PDF)."""
    clean = s.replace("~{", "").replace("_{", "").replace("^{", "").replace("}", "")
    return sum(_char_w(c) for c in clean) * size + 0.2


class Field:
    def __init__(self, name, value, x, y, angle=0, justify=None, hide=False, size=FONT, disp=None):
        self.name, self.value = name, value
        self.x, self.y, self.angle = x, y, angle
        self.justify, self.hide, self.size = justify, hide, size
        # angle as displayed on the sheet (eeschema swaps H/V for 90/270 symbols)
        self.disp = angle if disp is None else disp

    def bbox(self):
        if self.hide or not self.value:
            return None
        w = text_width(self.value, self.size)
        h = self.size * 1.25
        j = (self.justify or "").split()
        if self.disp in (90, 270):
            x0 = self.x - h / 2
            if "left" in j:
                y0, y1 = self.y - w, self.y
            elif "right" in j:
                y0, y1 = self.y, self.y + w
            else:
                y0, y1 = self.y - w / 2, self.y + w / 2
            return (x0, y0, x0 + h, y1)
        if "left" in j:
            x0 = self.x
        elif "right" in j:
            x0 = self.x - w
        else:
            x0 = self.x - w / 2
        if "bottom" in j:
            y0 = self.y - h
        elif "top" in j:
            y0 = self.y
        else:
            y0 = self.y - h / 2
        return (x0, y0, x0 + w, y0 + h)


class Placed:
    def __init__(self, sheet, lib, ref, value, x, y, rot=0, mirror=None, unit=1,
                 footprint="", props=None, in_bom=True, on_board=True, dnp=False,
                 datasheet=""):
        self.sheet = sheet
        self.lib = lib
        self.ref = ref
        self.value = value
        self.x, self.y = snap(x), snap(y)
        self.rot, self.mirror, self.unit = rot, mirror, unit
        self.footprint = footprint
        self.props = props or {}
        self.in_bom, self.on_board, self.dnp = in_bom, on_board, dnp
        self.datasheet = datasheet
        self.uuid = sheet.new_uuid("sym:" + ref)
        self.fields = {}
        self.instance_refs = None  # for multi-instance sheets: {path: ref}

    # geometry -----------------------------------------------------------
    def pin_obj(self, number):
        return self.lib.pins[str(number)]

    def P(self, number):
        p = self.pin_obj(number)
        return transform(p.x, p.y, self.x, self.y, self.rot, self.mirror)

    def toward_body(self, number):
        p = self.pin_obj(number)
        return dir_angle(p.angle, self.rot, self.mirror)

    def out(self, number):
        dx, dy = self.toward_body(number)
        return -dx, -dy

    def bbox(self):
        x0, y0, x1, y1 = self.lib.body
        pts = [transform(a, b, self.x, self.y, self.rot, self.mirror) for a, b in ((x0, y0), (x1, y1))]
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        return (min(xs), min(ys), max(xs), max(ys))

    def pin_segments(self):
        segs = []
        for p in self.lib.pins.values():
            if p.hidden or (p.unit not in (0, self.unit)):
                continue
            a = transform(p.x, p.y, self.x, self.y, self.rot, self.mirror)
            ix, iy = self.lib.pin_end_inner(p)
            b = transform(ix, iy, self.x, self.y, self.rot, self.mirror)
            segs.append((a, b))
        return segs

    # fields ------------------------------------------------------------
    def mkfield(self, name, value, x, y, justify=None, hide=False):
        """Create a field displayed horizontally at (x, y) with the given justification.

        For symbols rotated 90/270 eeschema swaps text orientation, so the field
        is stored at 90 degrees and centre-justified at the equivalent centre."""
        f = Field(name, value, round(x, 4), round(y, 4), 0, justify, hide)
        if self.rot in (90, 270):
            b = f.bbox()
            if b:
                cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
            else:
                cx, cy = x, y
            f = Field(name, value, round(cx, 4), round(cy, 4), 90, None, hide, disp=0)
        self.fields[name] = f
        return f

    def _vals(self):
        return self.ref, self.value

    def fields_right(self, gap=1.27, dy=0.0):
        x0, y0, x1, y1 = self.bbox()
        cy = (y0 + y1) / 2 + dy
        self.mkfield("Reference", self.ref, x1 + gap, cy - 0.3, "left bottom")
        self.mkfield("Value", self.value, x1 + gap, cy + 0.3, "left top")

    def fields_left(self, gap=1.27, dy=0.0):
        x0, y0, x1, y1 = self.bbox()
        cy = (y0 + y1) / 2 + dy
        self.mkfield("Reference", self.ref, x0 - gap, cy - 0.3, "right bottom")
        self.mkfield("Value", self.value, x0 - gap, cy + 0.3, "right top")

    def fields_above(self, gap=0.635, dx=0.0):
        x0, y0, x1, y1 = self.bbox()
        cx = (x0 + x1) / 2 + dx
        self.mkfield("Reference", self.ref, cx, y0 - gap - 1.6, "bottom")
        self.mkfield("Value", self.value, cx, y0 - gap, "bottom")

    def fields_below(self, gap=0.635, dx=0.0):
        x0, y0, x1, y1 = self.bbox()
        cx = (x0 + x1) / 2 + dx
        self.mkfield("Reference", self.ref, cx, y1 + gap, "top")
        self.mkfield("Value", self.value, cx, y1 + gap + 1.6, "top")

    def fields_ic(self, where="top", gap=0.635, dx=0.0):
        """Reference and value for IC boxes, kept clear of centred power pins."""
        x0, y0, x1, y1 = self.bbox()
        x0 += dx
        x1 += dx
        if where == "top":
            self.mkfield("Reference", self.ref, x0, y0 - gap - 1.6, "left bottom")
            self.mkfield("Value", self.value, x0, y0 - gap, "left bottom")
        elif where == "topright":
            self.mkfield("Reference", self.ref, x1, y0 - gap - 1.6, "right bottom")
            self.mkfield("Value", self.value, x1, y0 - gap, "right bottom")
        elif where == "bottom":
            self.mkfield("Reference", self.ref, x0, y1 + gap, "left top")
            self.mkfield("Value", self.value, x0, y1 + gap + 1.6, "left top")
        elif where == "bottomright":
            self.mkfield("Reference", self.ref, x1, y1 + gap, "right top")
            self.mkfield("Value", self.value, x1, y1 + gap + 1.6, "right top")
        elif where == "split":
            self.mkfield("Reference", self.ref, x0, y0 - gap, "left bottom")
            self.mkfield("Value", self.value, x0, y1 + gap, "left top")
        elif where == "splitright":
            self.mkfield("Reference", self.ref, x1, y0 - gap, "right bottom")
            self.mkfield("Value", self.value, x1, y1 + gap, "right top")

    def field_at(self, name, x, y, justify="left bottom", hide=False):
        val = self.ref if name == "Reference" else self.value if name == "Value" else self.props.get(name, "")
        return self.mkfield(name, val, x, y, justify, hide)

    def ensure_fields(self):
        if "Reference" not in self.fields:
            if self.lib.is_power:
                self.fields["Reference"] = Field("Reference", self.ref, self.x, self.y, 0, None, True)
            else:
                self.fields_right()
        if "Value" not in self.fields:
            self.fields_right()

    def text_items(self):
        self.ensure_fields()
        out = []
        for f in self.fields.values():
            b = f.bbox()
            if b:
                out.append((b, "%s.%s" % (self.ref, f.name)))
        return out


class Sheet:
    def __init__(self, project, file, title, paper="A3", comments=None):
        self.project = project
        self.file = file
        self.title = title
        self.paper = paper
        self.comments = comments or {}
        self.uuid = str(_uuid.uuid5(NS, "sheet:" + file))
        self._n = 0
        self.symbols = []
        self.wires = []
        self.labels = []
        self.hlabels = []
        self.noconnects = []
        self.texts = []
        self.rects = []
        self.sheet_syms = []
        self.junctions = []
        self.libs = {}
        self.pwr_n = 0
        self.expect = []  # (ref, pin, net) expected connectivity (net names local)

    def new_uuid(self, key):
        self._n += 1
        return str(_uuid.uuid5(NS, "%s:%d:%s" % (self.file, self._n, key)))

    # placement --------------------------------------------------------
    def add(self, lib, ref, value, x, y, rot=0, mirror=None, **kw):
        self.libs[lib.lib_id] = lib
        p = Placed(self, lib, ref, value, x, y, rot, mirror, **kw)
        self.symbols.append(p)
        return p

    def wire(self, *pts):
        pts = [(round(a, 4), round(b, 4)) for a, b in pts]
        for a, b in zip(pts, pts[1:]):
            if a == b:
                continue
            if a[0] != b[0] and a[1] != b[1]:
                raise ValueError("non-orthogonal wire %s-%s in %s" % (a, b, self.file))
            self.wires.append((a, b))

    def label(self, name, x, y, rot=0):
        just = {0: "left bottom", 180: "right bottom", 90: "left bottom", 270: "right bottom"}[rot]
        self.labels.append((name, round(x, 4), round(y, 4), rot, just))

    def hlabel(self, name, shape, x, y, rot):
        just = "left" if rot == 0 else "right" if rot == 180 else ("left" if rot == 90 else "right")
        self.hlabels.append((name, shape, round(x, 4), round(y, 4), rot, just))

    def nc(self, x, y):
        self.noconnects.append((round(x, 4), round(y, 4)))

    def text(self, s, x, y, size=FONT, justify="left top", bold=False):
        self.texts.append((s, x, y, size, justify, bold))

    def rect(self, x0, y0, x1, y1, dash=True):
        self.rects.append((x0, y0, x1, y1, dash))

    def power(self, lib, x, y, rot=0, show_value=True):
        """Place a power symbol with its pin at (x, y).

        rot: 0 = natural (GND down, supplies up); 90/270 sideways; 180 flipped."""
        self.pwr_n += 1
        ref = "#%s%s" % ("FLG" if lib.name == "PWR_FLAG" else "PWR", self.project.next_pwr())
        p = self.add(lib, ref, lib.props["Value"][0], x, y, rot)
        val = lib.props["Value"][0]
        ground = lib.name in ("GND", "GNDD")
        flag = lib.name == "PWR_FLAG"
        d = 3.81 if (ground or flag) else 3.556
        # direction the symbol graphic extends from the pin, on screen
        if ground:
            vec = {0: (0, 1), 90: (1, 0), 180: (0, -1), 270: (-1, 0)}[rot]
        else:
            vec = {0: (0, -1), 90: (-1, 0), 180: (0, 1), 270: (1, 0)}[rot]
        fang = 90 if rot in (90, 270) else 0
        w = text_width(val)
        if vec[0] == 0:
            fx, fy = x, y + vec[1] * d
        else:
            fx, fy = x + vec[0] * (2.54 + 0.9 + w / 2), y
        f = Field("Value", val, round(fx, 4), round(fy, 4), fang, None, hide=not show_value, disp=0)
        p.fields["Value"] = f
        p.fields["Reference"] = Field("Reference", ref, x, y, 0, None, hide=True)
        return p

    # connection helpers -------------------------------------------------
    def stub(self, sym, pin, length=2.54):
        x, y = sym.P(pin)
        dx, dy = sym.out(pin)
        end = (round(x + dx * length, 4), round(y + dy * length, 4))
        self.wire((x, y), end)
        return end

    def to_label(self, sym, pin, name, length=2.54):
        """Stub from a pin and a local net label at its end."""
        end = self.stub(sym, pin, length) if length else sym.P(pin)
        dx, dy = sym.out(pin)
        rot = {(1, 0): 0, (-1, 0): 180, (0, -1): 90, (0, 1): 270}[(dx, dy)]
        self.label(name, end[0], end[1], rot)
        self.expect.append((sym.ref, str(pin), name))
        return end

    def to_power(self, sym, pin, plib, length=2.54):
        end = self.stub(sym, pin, length) if length else sym.P(pin)
        dx, dy = sym.out(pin)
        if plib.name in ("GND", "GNDD"):
            if dy != 1:
                # route down to ground symbol
                pass
        self.power(plib, end[0], end[1])
        self.expect.append((sym.ref, str(pin), plib.props["Value"][0]))
        return end

    def nc_pin(self, sym, pin):
        x, y = sym.P(pin)
        self.nc(x, y)
        self.expect.append((sym.ref, str(pin), None))

    def expect_net(self, sym, pin, net):
        self.expect.append((sym.ref, str(pin), net))

    # serialisation -----------------------------------------------------
    def conn_points(self):
        """All pin connection points and sheet-pin points (deduplicated per symbol)."""
        pts = []
        for s in self.symbols:
            seen = set()
            for pnum, pin in s.lib.pins.items():
                if pin.unit not in (0, s.unit):
                    continue
                p = s.P(pnum)
                if p not in seen:
                    seen.add(p)
                    pts.append(p)
        for sh in self.sheet_syms:
            for name, shape, side, x, y in sh.pins:
                pts.append((x, y))
        return pts

    @staticmethod
    def _interior(pt, a, b):
        if a[0] == b[0] == pt[0] and min(a[1], b[1]) < pt[1] < max(a[1], b[1]):
            return True
        if a[1] == b[1] == pt[1] and min(a[0], b[0]) < pt[0] < max(a[0], b[0]):
            return True
        return False

    def split_wires(self):
        """Split wires wherever another wire end, a pin or a label sits on their interior."""
        targets = set(self.conn_points())
        for a, b in self.wires:
            targets.add(a)
            targets.add(b)
        for lab in self.labels:
            targets.add((lab[1], lab[2]))
        for lab in self.hlabels:
            targets.add((lab[2], lab[3]))
        changed = True
        while changed:
            changed = False
            out = []
            for a, b in self.wires:
                cut = None
                for t in targets:
                    if self._interior(t, a, b):
                        cut = t
                        break
                if cut:
                    out += [(a, cut), (cut, b)]
                    changed = True
                else:
                    out.append((a, b))
            self.wires = out
        # deduplicate
        seen = set()
        uniq = []
        for a, b in self.wires:
            k = tuple(sorted((a, b)))
            if k not in seen:
                seen.add(k)
                uniq.append((a, b))
        self.wires = uniq

    def compute_junctions(self):
        self.split_wires()
        count = {}
        for a, b in self.wires:
            count[a] = count.get(a, 0) + 1
            count[b] = count.get(b, 0) + 1
        for p in self.conn_points():
            if p in count:
                count[p] += 1
        self.junctions = sorted(p for p, n in count.items() if n >= 3)

    def lib_symbols_node(self):
        node = [S("lib_symbols")]
        for lid in sorted(self.libs):
            node.append(self.libs[lid].node)
        return node

    def symbol_node(self, s):
        s.ensure_fields()
        node = [S("symbol"), [S("lib_id"), s.lib.lib_id],
                [S("at"), num(s.x), num(s.y), num(s.rot)]]
        if s.mirror:
            node.append([S("mirror"), S(s.mirror)])
        node += [[S("unit"), S(str(s.unit))], [S("body_style"), S("1")],
                 [S("exclude_from_sim"), S("no")],
                 [S("in_bom"), S("yes" if s.in_bom else "no")],
                 [S("on_board"), S("yes" if s.on_board else "no")],
                 [S("in_pos_files"), S("yes" if s.on_board else "no")],
                 [S("dnp"), S("yes" if s.dnp else "no")],
                 [S("uuid"), s.uuid]]

        def prop(name, value, f=None, hide=False):
            if f is None:
                f = Field(name, value, s.x, s.y, 0, None, True)
            pn = [S("property"), name, value, [S("at"), num(f.x), num(f.y), num(f.angle)]]
            if hide or f.hide:
                pn.append([S("hide"), S("yes")])
            pn += [[S("show_name"), S("no")], [S("do_not_autoplace"), S("no")]]
            pn.append(eff(f.size, f.justify))
            return pn

        node.append(prop("Reference", s.ref, s.fields.get("Reference")))
        node.append(prop("Value", s.value, s.fields.get("Value")))
        node.append(prop("Footprint", s.footprint, hide=True))
        node.append(prop("Datasheet", s.datasheet, hide=True))
        desc = s.props.get("Description", s.lib.props.get("Description", ("",))[0])
        node.append(prop("Description", desc, hide=True))
        for k in sorted(s.props):
            if k == "Description":
                continue
            node.append(prop(k, s.props[k], s.fields.get(k), hide=k not in s.fields))
        for pnum in sorted(s.lib.pins, key=lambda v: (len(v), v)):
            node.append([S("pin"), pnum, [S("uuid"), s.sheet.new_uuid("pin:%s:%s" % (s.ref, pnum))]])
        paths = []
        if s.instance_refs:
            for path, ref in s.instance_refs:
                paths.append([S("path"), path, [S("reference"), ref], [S("unit"), S(str(s.unit))]])
        else:
            paths.append([S("path"), self.project.path_of(self), [S("reference"), s.ref],
                          [S("unit"), S(str(s.unit))]])
        node.append([S("instances"), [S("project"), self.project.name] + paths])
        return node

    def to_text(self):
        self.compute_junctions()
        root = [S("kicad_sch"), [S("version"), S("20260306")], [S("generator"), "eeschema"],
                [S("generator_version"), "10.0"], [S("uuid"), self.uuid], [S("paper"), self.paper]]
        tb = [S("title_block"), [S("title"), self.title], [S("date"), self.project.date],
              [S("rev"), self.project.rev], [S("company"), self.project.company]]
        for k in sorted(self.comments):
            tb.append([S("comment"), S(str(k)), self.comments[k]])
        root.append(tb)
        root.append(self.lib_symbols_node())
        for x0, y0, x1, y1, dash in self.rects:
            root.append([S("rectangle"), [S("start"), num(x0), num(y0)], [S("end"), num(x1), num(y1)],
                         [S("stroke"), [S("width"), num(0.1524)], [S("type"), S("dash" if dash else "solid")]],
                         [S("fill"), [S("type"), S("none")]], [S("uuid"), self.new_uuid("rect")]])
        for pt in self.junctions:
            root.append([S("junction"), [S("at"), num(pt[0]), num(pt[1])], [S("diameter"), S("0")],
                         [S("color"), S("0"), S("0"), S("0"), S("0")], [S("uuid"), self.new_uuid("j")]])
        for x, y in self.noconnects:
            root.append([S("no_connect"), [S("at"), num(x), num(y)], [S("uuid"), self.new_uuid("nc")]])
        for a, b in self.wires:
            root.append([S("wire"), [S("pts"), [S("xy"), num(a[0]), num(a[1])], [S("xy"), num(b[0]), num(b[1])]],
                         [S("stroke"), [S("width"), S("0")], [S("type"), S("default")]],
                         [S("uuid"), self.new_uuid("w")]])
        for s, x, y, size, just, bold in self.texts:
            root.append([S("text"), s, [S("exclude_from_sim"), S("no")], [S("at"), num(x), num(y), S("0")],
                         eff(size, just, bold=bold), [S("uuid"), self.new_uuid("t")]])
        for name, x, y, rot, just in self.labels:
            root.append([S("label"), name, [S("at"), num(x), num(y), num(rot)],
                         eff(FONT, just), [S("uuid"), self.new_uuid("l:" + name)]])
        for name, shape, x, y, rot, just in self.hlabels:
            root.append([S("hierarchical_label"), name, [S("shape"), S(shape)],
                         [S("at"), num(x), num(y), num(rot)], eff(FONT, just),
                         [S("uuid"), self.new_uuid("hl:" + name)]])
        for s in self.symbols:
            root.append(self.symbol_node(s))
        for sh in self.sheet_syms:
            root.append(sh.node())
        if self.project.root is self:
            root.append([S("sheet_instances"), [S("path"), "/", [S("page"), "1"]]])
        root.append([S("embedded_fonts"), S("no")])
        return dump(root) + "\n"


class SheetSymbol:
    """A hierarchical sheet symbol placed on a parent sheet."""

    def __init__(self, parent, child, name, x, y, w, h, page):
        self.parent, self.child, self.name = parent, child, name
        self.x, self.y, self.w, self.h = snap(x), snap(y), snap(w), snap(h)
        self.page = page
        self.uuid = parent.new_uuid("sheet:" + name)
        self.pins = []  # (name, shape, side, y)

    def pin(self, name, shape, side, dy):
        y = snap(self.y + dy)
        x = self.x if side == "left" else round(self.x + self.w, 4)
        self.pins.append((name, shape, side, x, y))
        return (x, y)

    def P(self, name):
        for n, shape, side, x, y in self.pins:
            if n == name:
                return (x, y)
        raise KeyError(name)

    def side(self, name):
        for n, shape, side, x, y in self.pins:
            if n == name:
                return side
        raise KeyError(name)

    def node(self):
        node = [S("sheet"), [S("at"), num(self.x), num(self.y)], [S("size"), num(self.w), num(self.h)],
                [S("exclude_from_sim"), S("no")], [S("in_bom"), S("yes")], [S("on_board"), S("yes")],
                [S("dnp"), S("no")], [S("fields_autoplaced"), S("yes")],
                [S("stroke"), [S("width"), num(0.1524)], [S("type"), S("solid")]],
                [S("fill"), [S("color"), S("0"), S("0"), S("0"), S("0.0000")]],
                [S("uuid"), self.uuid],
                [S("property"), "Sheetname", self.name, [S("at"), num(self.x), num(self.y - 0.7116), S("0")],
                 [S("show_name"), S("no")], [S("do_not_autoplace"), S("no")], eff(FONT, "left bottom")],
                [S("property"), "Sheetfile", self.child.file,
                 [S("at"), num(self.x), num(self.y + self.h + 0.5884), S("0")],
                 [S("show_name"), S("no")], [S("do_not_autoplace"), S("no")], eff(FONT, "left top")]]
        for name, shape, side, x, y in self.pins:
            rot = 180 if side == "left" else 0
            just = "left" if side == "left" else "right"
            node.append([S("pin"), name, S(shape), [S("at"), num(x), num(y), num(rot)],
                         [S("uuid"), self.parent.new_uuid("sp:%s:%s" % (self.name, name))], eff(FONT, just)])
        node.append([S("instances"), [S("project"), self.parent.project.name,
                                      [S("path"), self.parent.project.path_of(self.parent),
                                       [S("page"), str(self.page)]]]])
        return node


class Project:
    def __init__(self, name, date, rev, company):
        self.name, self.date, self.rev, self.company = name, date, rev, company
        self.root = None
        self.paths = {}
        self._pwr = 0

    def next_pwr(self):
        self._pwr += 1
        return "%03d" % self._pwr

    def path_of(self, sheet):
        return self.paths[sheet.file]


# ---------------------------------------------------------------------------
# Layout lint: approximate overlap checks used while laying out sheets.

def _ov(a, b, pad=0.0):
    return a[0] < b[2] - pad and b[0] < a[2] - pad and a[1] < b[3] - pad and b[1] < a[3] - pad


def _seg_box_hit(a, b, box, pad=0.15):
    x0, y0, x1, y1 = box[0] + pad, box[1] + pad, box[2] - pad, box[3] - pad
    if x0 >= x1 or y0 >= y1:
        return False
    if a[1] == b[1]:
        y = a[1]
        lo, hi = sorted((a[0], b[0]))
        return y0 < y < y1 and lo < x1 and hi > x0
    if a[0] == b[0]:
        x = a[0]
        lo, hi = sorted((a[1], b[1]))
        return x0 < x < x1 and lo < y1 and hi > y0
    return False


def label_box(name, x, y, rot, kind="label"):
    w = text_width(name)
    h = FONT * 1.1
    if kind == "hier":
        w += 2.8
        if rot == 0:
            return (x, y - h / 2 - 0.3, x + w, y + h / 2 + 0.3)
        if rot == 180:
            return (x - w, y - h / 2 - 0.3, x, y + h / 2 + 0.3)
        if rot == 90:
            return (x - h / 2 - 0.3, y - w, x + h / 2 + 0.3, y)
        return (x - h / 2 - 0.3, y, x + h / 2 + 0.3, y + w)
    if rot == 0:
        return (x + 0.3, y - h - 0.25, x + w, y - 0.25)
    if rot == 180:
        return (x - w, y - h - 0.25, x - 0.3, y - 0.25)
    if rot == 90:
        return (x - h - 0.25, y - w, x - 0.25, y - 0.3)
    return (x - h - 0.25, y + 0.3, x - 0.25, y + w)


def lint(sheet):
    """Return a list of human-readable layout problems."""
    probs = []
    texts = []   # (box, tag)
    bodies = []  # (box, tag)
    for s in sheet.symbols:
        s.ensure_fields()
        texts += s.text_items()
        bx = s.bbox()
        bodies.append((bx, s.ref))
    for name, x, y, rot, just in sheet.labels:
        texts.append((label_box(name, x, y, rot), "label " + name))
    for name, shape, x, y, rot, just in sheet.hlabels:
        texts.append((label_box(name, x, y, rot, "hier"), "hlabel " + name))
    for s, x, y, size, just, bold in sheet.texts:
        lines = s.split("\n")
        w = max(text_width(l, size) for l in lines)
        h = size * (1.65 * (len(lines) - 1) + 1.45)
        j = just.split()
        x0 = x if "left" in j else x - w if "right" in j else x - w / 2
        y0 = y - 0.4 * size if "top" in j else y - h if "bottom" in j else y - h / 2
        texts.append(((x0, y0, x0 + w, y0 + h), "text " + lines[0][:20]))
    for sh in sheet.sheet_syms:
        bodies.append(((sh.x, sh.y, sh.x + sh.w, sh.y + sh.h), "sheet " + sh.name))
    # frames: block rectangles must not be crossed by text or symbol bodies;
    # nothing may enter the A3 title block
    frames = [(r[0], r[1], r[2], r[3]) for r in sheet.rects]
    keepout = [(300.2, 251.8, 420.0, 297.0)] if sheet.paper == "A3" else []
    def _crosses(bx, fr):
        if not _ov(bx, fr, 0.0):
            return False
        inside = bx[0] >= fr[0] and bx[1] >= fr[1] and bx[2] <= fr[2] and bx[3] <= fr[3]
        return not inside
    for tb, tag in texts:
        for fr in frames:
            if _crosses(tb, fr):
                probs.append("text crosses frame: %s / %s" % (tag, fr))
        for ko in keepout:
            if _ov(tb, ko, 0.0):
                probs.append("text in title block: %s" % tag)
    for bb, ref in bodies:
        for fr in frames:
            if _crosses(bb, fr):
                probs.append("body crosses frame: %s / %s" % (ref, fr))
        for ko in keepout:
            if _ov(bb, ko, 0.0):
                probs.append("body in title block: %s" % ref)
    for fr in frames:
        for ko in keepout:
            if _ov(fr, ko, 0.0):
                probs.append("frame enters title block: %s" % (fr,))
    for i in range(len(frames)):
        for j in range(i + 1, len(frames)):
            if _ov(frames[i], frames[j], 0.0):
                probs.append("frames overlap: %s / %s" % (frames[i], frames[j]))
    # text vs text
    for i in range(len(texts)):
        for j in range(i + 1, len(texts)):
            if _ov(texts[i][0], texts[j][0], 0.1):
                probs.append("text overlap: %s / %s" % (texts[i][1], texts[j][1]))
    # text vs bodies
    for tb, tag in texts:
        for bb, ref in bodies:
            if tag.startswith("text ") and ref.startswith("sheet"):
                continue
            if _ov(tb, bb, 0.1):
                probs.append("text over body: %s / %s" % (tag, ref))
    # text vs wires
    for tb, tag in texts:
        for a, b in sheet.wires:
            if _seg_box_hit(a, b, tb):
                probs.append("wire through text: %s  wire %s-%s" % (tag, a, b))
                break
    # text vs pins
    for tb, tag in texts:
        for s in sheet.symbols:
            for a, b in s.pin_segments():
                if _seg_box_hit(a, b, tb, 0.25):
                    probs.append("pin through text: %s / %s" % (tag, s.ref))
                    break
    # wires through bodies
    for a, b in sheet.wires:
        for bb, ref in bodies:
            if ref.startswith("#"):
                continue
            if _seg_box_hit(a, b, bb, 0.3):
                probs.append("wire through body: %s %s-%s" % (ref, a, b))
    return probs
