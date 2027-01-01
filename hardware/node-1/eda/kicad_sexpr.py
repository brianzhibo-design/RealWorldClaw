#!/usr/bin/env python3
"""Deterministic KiCad 8/9 S-expression builder & validator for RWC Industrial Node-1.

Pure Python standard-library module (zero external EDA dependencies) generating valid:
  - KiCad 8/9 hierarchical schematics (`.kicad_sch`, version 20231120)
  - KiCad 8/9 4-layer PCB starter layouts (`.kicad_pcb`, version 20240108)
  - KiCad 8/9 project files (`.kicad_pro`, netclasses & sheet index)
  - Strict S-expression tokenizer/parser for structural verification
"""
from __future__ import annotations

import math
import uuid
from dataclasses import dataclass, field
from typing import Any

# Fixed deterministic UUIDv5 namespace for reproducible bit-identical KiCad outputs.
_UUID_NS = uuid.UUID("8e74b540-4161-5f20-a11d-9c52b0de0001")

KICAD_SCH_VERSION = 20231120
KICAD_PCB_VERSION = 20240108
GENERATOR_NAME = "rwc_node1_eda_gen"
GENERATOR_VERSION = "1.0"
GRID_MM = 2.54


def det_uuid(key: str) -> str:
    """Return a deterministic RFC 4122 UUIDv5 for any stable structural key."""
    return str(uuid.uuid5(_UUID_NS, key))


def q(text: str) -> str:
    """Quote and escape a string for KiCad S-expression syntax."""
    escaped = (
        str(text)
        .replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\r", " ")
        .replace("\n", "\\n")
    )
    return f'"{escaped}"'


def snap(val: float, grid: float = GRID_MM) -> float:
    """Snap coordinate in mm to KiCad schematic 2.54 mm grid."""
    return round(round(val / grid) * grid, 2)


def fmt(val: float) -> str:
    """Format floating-point coordinate cleanly without trailing noise."""
    s = f"{val:.4f}".rstrip("0").rstrip(".")
    return "0" if s in ("", "-0") else s


# ---------------------------------------------------------------------------
# Strict S-expression Parser (for generation self-check & independent ERC)
# ---------------------------------------------------------------------------

def parse_sexpr(text: str) -> list[Any]:
    """Parse KiCad S-expression text into nested Python lists/strings.

    Raises ValueError on unbalanced parentheses, stray closing parens,
    or unterminated string literals.
    """
    stack: list[list[Any]] = [[]]
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch in " \t\r\n":
            i += 1
            continue
        if ch == "(":
            node: list[Any] = []
            stack[-1].append(node)
            stack.append(node)
            i += 1
            continue
        if ch == ")":
            if len(stack) <= 1:
                raise ValueError(f"Unmatched closing ')' at char offset {i}")
            stack.pop()
            i += 1
            continue
        if ch == '"':
            i += 1
            buf: list[str] = []
            closed = False
            while i < n:
                c = text[i]
                if c == "\\":
                    if i + 1 >= n:
                        raise ValueError(f"Unterminated escape sequence at offset {i}")
                    nxt = text[i + 1]
                    if nxt == "n":
                        buf.append("\n")
                    elif nxt == "t":
                        buf.append("\t")
                    else:
                        buf.append(nxt)
                    i += 2
                    continue
                if c == '"':
                    closed = True
                    i += 1
                    break
                buf.append(c)
                i += 1
            if not closed:
                raise ValueError("Unterminated quoted string literal")
            stack[-1].append("".join(buf))
            continue
        # Bare atom
        start = i
        while i < n and text[i] not in ' \t\r\n()"':
            i += 1
        stack[-1].append(text[start:i])

    if len(stack) != 1:
        raise ValueError(f"Unclosed '(' — {len(stack) - 1} level(s) still open at EOF")
    return stack[0]


# ---------------------------------------------------------------------------
# Schematic Symbol Definitions & Sheet Builder
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class PinDef:
    """Pin definition inside a schematic library symbol."""

    number: str
    name: str
    etype: str = "bidirectional"  # input|output|bidirectional|passive|power_in|power_out|open_collector|no_connect
    side: str = "L"  # L|R|T|B


@dataclass
class SymbolDef:
    """KiCad library symbol definition with deterministic rectangular layout."""

    lib_id: str
    prefix: str
    pins: list[PinDef]
    body_w: float = 0.0
    body_h: float = 0.0
    is_power: bool = False
    pin_len: float = 2.54
    _pin_coords: dict[str, tuple[float, float, int]] = field(default_factory=dict, init=False)

    def __post_init__(self) -> None:
        left = [p for p in self.pins if p.side == "L"]
        right = [p for p in self.pins if p.side == "R"]
        top = [p for p in self.pins if p.side == "T"]
        bot = [p for p in self.pins if p.side == "B"]

        if self.is_power:
            # Power flag/symbol: single pin at (0, 0), angle 90 (pointing up) or 270
            for p in self.pins:
                self._pin_coords[p.number] = (0.0, 0.0, 90)
            self.body_w = 2.54
            self.body_h = 2.54
            return

        max_lr = max(len(left), len(right), 1)
        max_tb = max(len(top), len(bot), 0)
        max_name_len = max((len(p.name) for p in self.pins), default=4)

        min_w = snap(max(10.16, (max_tb + 2) * GRID_MM, (max_name_len * 1.15 + 6.0)))
        if len(left) > 0 and len(right) > 0:
            min_w = snap(max(min_w, (max_name_len * 1.8 + 8.0)))
        min_h = snap(max(7.62, (max_lr + 1) * GRID_MM))

        self.body_w = snap(self.body_w) if self.body_w > 0 else min_w
        self.body_h = snap(self.body_h) if self.body_h > 0 else min_h

        # Ensure half-dimensions lie on grid for exact 2.54mm pin alignment
        half_w = snap(self.body_w / 2.0)
        half_h = snap(self.body_h / 2.0)
        self.body_w = round(half_w * 2.0, 2)
        self.body_h = round(half_h * 2.0, 2)

        # In KiCad lib_symbols, +Y is UP. In placed schematic coordinates, +Y is DOWN!
        # When placed at (cx, cy) with rot=0, lib pin (px, py_lib) lands at (cx + px, cy - py_lib).
        # Pin orientation: 0=points right (from left edge inward), 180=points left (from right edge inward),
        # 270=points down (from top edge inward), 90=points up (from bottom edge inward).
        if left:
            y_start = snap(((len(left) - 1) / 2.0) * GRID_MM)
            for idx, p in enumerate(left):
                py = round(y_start - idx * GRID_MM, 2)
                px = round(-(half_w + self.pin_len), 2)
                self._pin_coords[p.number] = (px, py, 0)
        if right:
            y_start = snap(((len(right) - 1) / 2.0) * GRID_MM)
            for idx, p in enumerate(right):
                py = round(y_start - idx * GRID_MM, 2)
                px = round(half_w + self.pin_len, 2)
                self._pin_coords[p.number] = (px, py, 180)
        if top:
            x_start = snap(-((len(top) - 1) / 2.0) * GRID_MM)
            for idx, p in enumerate(top):
                px = round(x_start + idx * GRID_MM, 2)
                py = round(half_h + self.pin_len, 2)
                self._pin_coords[p.number] = (px, py, 270)
        if bot:
            x_start = snap(-((len(bot) - 1) / 2.0) * GRID_MM)
            for idx, p in enumerate(bot):
                px = round(x_start + idx * GRID_MM, 2)
                py = round(-(half_h + self.pin_len), 2)
                self._pin_coords[p.number] = (px, py, 90)

    def pin_local(self, pin_num: str) -> tuple[float, float, int]:
        return self._pin_coords[str(pin_num)]

    def render_lib_symbol(self) -> str:
        """Render valid KiCad 8/9 `(symbol ...)` block for `(lib_symbols ...)`."""
        sym_name = self.lib_id.split(":", 1)[-1]
        lines = [f"    (symbol {q(self.lib_id)}"]
        if self.is_power:
            lines.append("      (power)")
        lines.append("      (pin_numbers (hide no))")
        lines.append("      (pin_names (offset 1.016))")
        lines.append("      (exclude_from_sim no)")
        lines.append("      (in_bom yes)" if not self.is_power else "      (in_bom no)")
        lines.append("      (on_board yes)" if not self.is_power else "      (on_board no)")

        half_w = self.body_w / 2.0
        half_h = self.body_h / 2.0
        ref_y = round(half_h + 1.905, 3)
        val_y = round(-(half_h + 1.905), 3)

        lines.append(
            f'      (property "Reference" {q(self.prefix)} (at 0 {fmt(ref_y)} 0) '
            f"(effects (font (size 1.27 1.27))"
            + (" (hide yes)" if self.is_power else "")
            + "))"
        )
        lines.append(
            f'      (property "Value" {q(sym_name)} (at 0 {fmt(val_y)} 0) '
            f"(effects (font (size 1.27 1.27))))"
        )
        lines.append(
            '      (property "Footprint" "" (at 0 0 0) '
            "(effects (font (size 1.27 1.27)) (hide yes)))"
        )
        lines.append(
            '      (property "Datasheet" "" (at 0 0 0) '
            "(effects (font (size 1.27 1.27)) (hide yes)))"
        )

        # Graphics unit _0_1
        lines.append(f'      (symbol {q(sym_name + "_0_1")}')
        if self.is_power:
            if "GND" in sym_name.upper() or "PE" in sym_name.upper():
                lines.append(
                    "        (polyline (pts (xy 0 0) (xy 0 -1.27) (xy 1.27 -1.27) "
                    "(xy 0 -2.54) (xy -1.27 -1.27) (xy 0 -1.27)) "
                    "(stroke (width 0.254) (type default)) (fill (type none)))"
                )
            else:
                lines.append(
                    "        (polyline (pts (xy -0.762 1.27) (xy 0 2.54) (xy 0.762 1.27)) "
                    "(stroke (width 0.254) (type default)) (fill (type none)))"
                )
                lines.append(
                    "        (polyline (pts (xy 0 0) (xy 0 2.54)) "
                    "(stroke (width 0.254) (type default)) (fill (type none)))"
                )
        else:
            lines.append(
                f"        (rectangle (start {fmt(-half_w)} {fmt(half_h)}) "
                f"(end {fmt(half_w)} {fmt(-half_h)}) "
                "(stroke (width 0.254) (type default)) (fill (type background)))"
            )
        lines.append("      )")

        # Pins unit _1_1
        lines.append(f'      (symbol {q(sym_name + "_1_1")}')
        for p in self.pins:
            px, py, rot = self._pin_coords[p.number]
            plen = 0.0 if self.is_power else self.pin_len
            hide_str = " (hide yes)" if self.is_power else ""
            lines.append(
                f"        (pin {p.etype} line (at {fmt(px)} {fmt(py)} {rot}) (length {fmt(plen)}){hide_str}"
                f" (name {q(p.name)} (effects (font (size 1.016 1.016))))"
                f" (number {q(p.number)} (effects (font (size 1.016 1.016)))))"
            )
        lines.append("      )")
        lines.append("    )")
        return "\n".join(lines)


@dataclass
class PlacedSymbol:
    ref: str
    value: str
    footprint: str
    lcsc: str
    lib_id: str
    x: float
    y: float
    rot: int
    sym_uuid: str
    sym_def: SymbolDef
    datasheet: str = ""
    description: str = ""
    in_bom: bool = True
    on_board: bool = True
    pin_uuids: dict[str, str] = field(default_factory=dict)

    def pin_world(self, pin_num: str) -> tuple[float, float, int]:
        """Return world (x, y, outward_angle_deg) of a pin tip on the schematic sheet."""
        lx, ly, lrot = self.sym_def.pin_local(str(pin_num))
        # KiCad lib Y+ is up, schematic Y+ is down: (lx, -ly) for rot=0
        rad = math.radians(self.rot)
        c, s = math.cos(rad), math.sin(rad)
        rx = lx * c + ly * s
        ry = -lx * s + ly * c
        wx = round(self.x + rx, 2)
        wy = round(self.y - ry, 2)
        # Outward stub angle in schematic coordinates (0=+X, 180=-X, 90=+Y down, 270=-Y up)
        out_map = {0: 180, 180: 0, 270: 270, 90: 90}
        out_dir = (out_map.get(lrot, 180) + self.rot) % 360
        return (wx, wy, out_dir)


class SchematicSheet:
    """Builder for one KiCad 8/9 `.kicad_sch` file (root or hierarchical sub-sheet)."""

    def __init__(
        self,
        *,
        sheet_id: str,
        filename: str,
        title: str,
        page_num: int,
        root_uuid: str,
        paper: str = "A3",
        is_root: bool = False,
        project_name: str = "rwc_node1",
        rev: str = "Rev A",
        date: str = "2026-01-01",
    ) -> None:
        self.sheet_id = sheet_id
        self.filename = filename
        self.title = title
        self.page_num = page_num
        self.root_uuid = root_uuid
        self.uuid = root_uuid if is_root else det_uuid(f"sheet:{sheet_id}")
        self.paper = paper
        self.is_root = is_root
        self.project_name = project_name
        self.rev = rev
        self.date = date

        self.lib_symbols: dict[str, SymbolDef] = {}
        self.placed: dict[str, PlacedSymbol] = {}
        self.power_instances: list[PlacedSymbol] = []
        self.wires: list[tuple[float, float, float, float, str]] = []
        self.junctions: list[tuple[float, float, str]] = []
        self.no_connects: list[tuple[float, float, str]] = []
        self.labels: list[tuple[str, str, float, float, int, str, str]] = []
        # label tuple: (kind: label|global_label|hierarchical_label, name, x, y, rot, shape, uuid)
        self.notes: list[tuple[float, float, str, float, str]] = []
        self.boxes: list[tuple[float, float, float, float, str, str]] = []
        self.subsheets: list[dict[str, Any]] = []
        self.sheet_instances_meta: list[tuple[str, str]] = []
        # Machine-readable connectivity captured directly during schematic assembly
        self.connections: list[dict[str, str]] = []
        self._pwr_counter = 0

    def register_symbol(self, sym: SymbolDef) -> None:
        self.lib_symbols[sym.lib_id] = sym

    def _ensure_power_symbol(self, rail_name: str) -> SymbolDef:
        lib_id = f"power:{rail_name}"
        if lib_id not in self.lib_symbols:
            sym = SymbolDef(
                lib_id=lib_id,
                prefix="#PWR",
                pins=[PinDef("1", rail_name, "power_in", "B")],
                is_power=True,
            )
            self.lib_symbols[lib_id] = sym
        return self.lib_symbols[lib_id]

    def place_symbol(
        self,
        *,
        ref: str,
        value: str,
        footprint: str,
        lcsc: str,
        sym_def: SymbolDef,
        x: float,
        y: float,
        rot: int = 0,
        datasheet: str = "",
        description: str = "",
        in_bom: bool = True,
        on_board: bool = True,
    ) -> PlacedSymbol:
        self.register_symbol(sym_def)
        sx, sy = snap(x), snap(y)
        suuid = det_uuid(f"sym:{self.sheet_id}:{ref}")
        puuids = {p.number: det_uuid(f"pin:{self.sheet_id}:{ref}:{p.number}") for p in sym_def.pins}
        ps = PlacedSymbol(
            ref=ref,
            value=value,
            footprint=footprint,
            lcsc=lcsc,
            lib_id=sym_def.lib_id,
            x=sx,
            y=sy,
            rot=rot,
            sym_uuid=suuid,
            sym_def=sym_def,
            datasheet=datasheet,
            description=description,
            in_bom=in_bom,
            on_board=on_board,
            pin_uuids=puuids,
        )
        self.placed[ref] = ps
        return ps

    def add_wire(self, x1: float, y1: float, x2: float, y2: float, tag: str = "") -> None:
        idx = len(self.wires)
        uid = det_uuid(f"wire:{self.sheet_id}:{idx}:{tag}:{x1:.2f},{y1:.2f},{x2:.2f},{y2:.2f}")
        self.wires.append((round(x1, 2), round(y1, 2), round(x2, 2), round(y2, 2), uid))

    def add_junction(self, x: float, y: float) -> None:
        idx = len(self.junctions)
        uid = det_uuid(f"junc:{self.sheet_id}:{idx}:{x:.2f},{y:.2f}")
        self.junctions.append((round(x, 2), round(y, 2), uid))

    def add_label(
        self,
        name: str,
        x: float,
        y: float,
        *,
        kind: str = "label",
        rot: int = 0,
        shape: str = "bidirectional",
    ) -> None:
        idx = len(self.labels)
        uid = det_uuid(f"lbl:{self.sheet_id}:{idx}:{kind}:{name}:{x:.2f},{y:.2f}")
        self.labels.append((kind, name, round(x, 2), round(y, 2), rot, shape, uid))

    def add_note(self, x: float, y: float, text: str, size: float = 1.6) -> None:
        idx = len(self.notes)
        uid = det_uuid(f"note:{self.sheet_id}:{idx}:{x:.2f},{y:.2f}")
        self.notes.append((round(x, 2), round(y, 2), text, size, uid))

    def add_box(self, x: float, y: float, w: float, h: float, title: str) -> None:
        idx = len(self.boxes)
        uid = det_uuid(f"box:{self.sheet_id}:{idx}:{title}")
        self.boxes.append((round(x, 2), round(y, 2), round(w, 2), round(h, 2), title, uid))

    def connect_pin(
        self,
        ref: str,
        pin_num: str,
        net_name: str,
        *,
        label_kind: str = "global_label",
        shape: str = "bidirectional",
        stub_mm: float = 5.08,
        use_power_symbol: bool = False,
    ) -> tuple[float, float]:
        """Wire a symbol pin outward by `stub_mm` and terminate with net label or power flag."""
        ps = self.placed[ref]
        pnum = str(pin_num)
        wx, wy, out_dir = ps.pin_world(pnum)

        if out_dir == 180:
            ex, ey = round(wx - stub_mm, 2), wy
            lrot = 180
        elif out_dir == 0:
            ex, ey = round(wx + stub_mm, 2), wy
            lrot = 0
        elif out_dir == 270:
            ex, ey = wx, round(wy - stub_mm, 2)
            lrot = 90
        else:
            ex, ey = wx, round(wy + stub_mm, 2)
            lrot = 270

        self.add_wire(wx, wy, ex, ey, tag=f"{ref}.{pnum}->{net_name}")

        if use_power_symbol:
            pwr_sym = self._ensure_power_symbol(net_name)
            self._pwr_counter += 1
            pwr_ref = f"#PWR{self.page_num:02d}{self._pwr_counter:03d}"
            suuid = det_uuid(f"pwr:{self.sheet_id}:{pwr_ref}:{net_name}")
            pwr_ps = PlacedSymbol(
                ref=pwr_ref,
                value=net_name,
                footprint="",
                lcsc="",
                lib_id=pwr_sym.lib_id,
                x=ex,
                y=ey,
                rot=0,
                sym_uuid=suuid,
                sym_def=pwr_sym,
                in_bom=False,
                on_board=False,
                pin_uuids={"1": det_uuid(f"pwrpin:{self.sheet_id}:{pwr_ref}:1")},
            )
            self.power_instances.append(pwr_ps)
        else:
            self.add_label(net_name, ex, ey, kind=label_kind, rot=lrot, shape=shape)

        pdef = next((p for p in ps.sym_def.pins if p.number == pnum), None)
        self.connections.append(
            {
                "sheet": self.filename,
                "ref": ref,
                "pin": pnum,
                "pin_name": pdef.name if pdef else pnum,
                "pin_type": pdef.etype if pdef else "passive",
                "net": net_name,
            }
        )
        return (ex, ey)

    def mark_no_connect(self, ref: str, pin_num: str) -> None:
        ps = self.placed[ref]
        wx, wy, _ = ps.pin_world(str(pin_num))
        uid = det_uuid(f"nc:{self.sheet_id}:{ref}:{pin_num}")
        self.no_connects.append((wx, wy, uid))

    def add_subsheet(
        self,
        *,
        sheet_name: str,
        sheet_file: str,
        sheet_uuid: str,
        x: float,
        y: float,
        w: float,
        h: float,
        pins: list[tuple[str, str]],  # (pin_name, dir: input|output|bidirectional|passive)
    ) -> None:
        self.subsheets.append(
            {
                "name": sheet_name,
                "file": sheet_file,
                "uuid": sheet_uuid,
                "x": snap(x),
                "y": snap(y),
                "w": snap(w),
                "h": snap(h),
                "pins": pins,
            }
        )

    def _inst_path(self) -> str:
        return f"/{self.root_uuid}" if self.is_root else f"/{self.root_uuid}/{self.uuid}"

    def render(self) -> str:
        """Render complete valid KiCad 8/9 `.kicad_sch` S-expression file."""
        lines: list[str] = [
            "(kicad_sch",
            f"  (version {KICAD_SCH_VERSION})",
            f"  (generator {q(GENERATOR_NAME)})",
            f"  (generator_version {q(GENERATOR_VERSION)})",
            f"  (uuid {q(self.uuid)})",
            f"  (paper {q(self.paper)})",
            "  (title_block",
            f"    (title {q(self.title)})",
            f"    (date {q(self.date)})",
            f"    (rev {q(self.rev)})",
            '    (company "RealWorldClaw Open Hardware")',
            '    (comment 1 "RWC Industrial Node-1 — 100% Open-Source Industrial AI Edge Controller")',
            '    (comment 2 "Deterministic single-source-of-truth build from specs/pinmap_and_bom.json")',
            "  )",
            "  (lib_symbols",
        ]

        for lib_id in sorted(self.lib_symbols.keys()):
            lines.append(self.lib_symbols[lib_id].render_lib_symbol())
        lines.append("  )")

        # Visual grouping boxes & notes
        for bx, by, bw, bh, btitle, buid in self.boxes:
            lines.append(
                f"  (rectangle (start {fmt(bx)} {fmt(by)}) (end {fmt(bx + bw)} {fmt(by + bh)}) "
                f"(stroke (width 0.2) (type dash) (color 80 110 140 1)) "
                f"(fill (type none)) (uuid {q(buid)}))"
            )
            tuid = det_uuid(f"boxtitle:{buid}")
            lines.append(
                f"  (text {q(btitle)} (exclude_from_sim no) (at {fmt(bx + 2.54)} {fmt(by + 3.81)} 0) "
                f"(effects (font (size 2.0 2.0) (bold yes)) (justify left)) (uuid {q(tuid)}))"
            )

        for nx, ny, ntext, nsize, nuid in self.notes:
            lines.append(
                f"  (text {q(ntext)} (exclude_from_sim no) (at {fmt(nx)} {fmt(ny)} 0) "
                f"(effects (font (size {fmt(nsize)} {fmt(nsize)})) (justify left)) (uuid {q(nuid)}))"
            )

        # Wires, junctions, no-connects
        for x1, y1, x2, y2, uid in self.wires:
            lines.append(
                f"  (wire (pts (xy {fmt(x1)} {fmt(y1)}) (xy {fmt(x2)} {fmt(y2)})) "
                f"(stroke (width 0) (type default)) (uuid {q(uid)}))"
            )
        for jx, jy, uid in self.junctions:
            lines.append(
                f"  (junction (at {fmt(jx)} {fmt(jy)}) (diameter 0) (color 0 0 0 0) (uuid {q(uid)}))"
            )
        for ncx, ncy, uid in self.no_connects:
            lines.append(f"  (no_connect (at {fmt(ncx)} {fmt(ncy)}) (uuid {q(uid)}))")

        # Labels (local, global, hierarchical)
        for kind, lname, lx, ly, lrot, lshape, luid in self.labels:
            just = "right" if lrot == 180 else "left"
            if kind == "label":
                lines.append(
                    f"  (label {q(lname)} (at {fmt(lx)} {fmt(ly)} {lrot}) (fields_autoplaced yes) "
                    f"(effects (font (size 1.27 1.27)) (justify {just} bottom)) (uuid {q(luid)}))"
                )
            elif kind == "global_label":
                lines.append(
                    f"  (global_label {q(lname)} (shape {lshape}) (at {fmt(lx)} {fmt(ly)} {lrot}) "
                    f"(fields_autoplaced yes) (effects (font (size 1.27 1.27)) (justify {just})) "
                    f"(uuid {q(luid)}))"
                )
            elif kind == "hierarchical_label":
                lines.append(
                    f"  (hierarchical_label {q(lname)} (shape {lshape}) (at {fmt(lx)} {fmt(ly)} {lrot}) "
                    f"(fields_autoplaced yes) (effects (font (size 1.27 1.27)) (justify {just})) "
                    f"(uuid {q(luid)}))"
                )

        # Placed component & power symbols
        inst_path = self._inst_path()
        for ps in [*self.placed.values(), *self.power_instances]:
            half_h = ps.sym_def.body_h / 2.0
            ref_y = round(ps.y - half_h - 2.0, 2)
            val_y = round(ps.y + half_h + 2.0, 2)
            lines.append(
                f"  (symbol (lib_id {q(ps.lib_id)}) (at {fmt(ps.x)} {fmt(ps.y)} {ps.rot}) (unit 1)"
            )
            lines.append(
                f"    (exclude_from_sim no) (in_bom {'yes' if ps.in_bom else 'no'}) "
                f"(on_board {'yes' if ps.on_board else 'no'}) (dnp no)"
            )
            lines.append(f"    (uuid {q(ps.sym_uuid)})")
            hide_ref = " (hide yes)" if ps.sym_def.is_power else ""
            lines.append(
                f'    (property "Reference" {q(ps.ref)} (at {fmt(ps.x)} {fmt(ref_y)} 0) '
                f"(effects (font (size 1.27 1.27)){hide_ref}))"
            )
            lines.append(
                f'    (property "Value" {q(ps.value)} (at {fmt(ps.x)} {fmt(val_y)} 0) '
                "(effects (font (size 1.27 1.27))))"
            )
            lines.append(
                f'    (property "Footprint" {q(ps.footprint)} (at {fmt(ps.x)} {fmt(ps.y)} 0) '
                "(effects (font (size 1.27 1.27)) (hide yes)))"
            )
            lines.append(
                f'    (property "Datasheet" {q(ps.datasheet)} (at {fmt(ps.x)} {fmt(ps.y)} 0) '
                "(effects (font (size 1.27 1.27)) (hide yes)))"
            )
            if ps.lcsc:
                lines.append(
                    f'    (property "LCSC" {q(ps.lcsc)} (at {fmt(ps.x)} {fmt(ps.y)} 0) '
                    "(effects (font (size 1.27 1.27)) (hide yes)))"
                )
            if ps.description:
                lines.append(
                    f'    (property "Description" {q(ps.description)} (at {fmt(ps.x)} {fmt(ps.y)} 0) '
                    "(effects (font (size 1.27 1.27)) (hide yes)))"
                )
            for pnum, puuid in ps.pin_uuids.items():
                lines.append(f"    (pin {q(pnum)} (uuid {q(puuid)}))")
            lines.append(
                f"    (instances (project {q(self.project_name)} "
                f"(path {q(inst_path)} (reference {q(ps.ref)}) (unit 1))))"
            )
            lines.append("  )")

        # Hierarchical sub-sheet blocks (root sheet only)
        for sh in self.subsheets:
            sx, sy, sw, shh = sh["x"], sh["y"], sh["w"], sh["h"]
            lines.append(
                f"  (sheet (at {fmt(sx)} {fmt(sy)}) (size {fmt(sw)} {fmt(shh)}) "
                "(exclude_from_sim no) (in_bom yes) (on_board yes) (dnp no)"
            )
            lines.append("    (stroke (width 0.254) (type solid)) (fill (color 245 248 252 1))")
            lines.append(f"    (uuid {q(sh['uuid'])})")
            lines.append(
                f'    (property "Sheetname" {q(sh["name"])} (at {fmt(sx)} {fmt(sy - 1.5)} 0) '
                "(effects (font (size 1.6 1.6) (bold yes)) (justify left bottom)))"
            )
            lines.append(
                f'    (property "Sheetfile" {q(sh["file"])} (at {fmt(sx)} {fmt(sy + shh + 1.5)} 0) '
                "(effects (font (size 1.27 1.27)) (justify left top)))"
            )
            for idx, (pname, pdir) in enumerate(sh["pins"]):
                py = round(sy + 5.08 + idx * 2.54, 2)
                puid = det_uuid(f"shpin:{sh['uuid']}:{pname}")
                lines.append(
                    f"    (pin {q(pname)} {pdir} (at {fmt(sx + sw)} {fmt(py)} 0) "
                    "(effects (font (size 1.016 1.016)) (justify right)) "
                    f"(uuid {q(puid)}))"
                )
            lines.append("  )")

        # Sheet instances table
        lines.append("  (sheet_instances")
        if self.sheet_instances_meta:
            for spath, pnum_str in self.sheet_instances_meta:
                lines.append(f"    (path {q(spath)} (page {q(pnum_str)}))")
        else:
            lines.append(f'    (path "/" (page {q(str(self.page_num))}))')
        lines.append("  )")
        lines.append(")")
        return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# KiCad 8/9 4-Layer PCB Starter Layout Builder
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class PcbPad:
    num: str
    dx: float
    dy: float  # CAD local Y (+Y up); builder converts to KiCad Y (+Y down)
    w: float
    h: float
    shape: str = "rect"  # rect|circle|oval
    drill: float = 0.0
    net: str = ""
    npth: bool = False


@dataclass
class PcbFootprint:
    ref: str
    value: str
    fp_id: str
    x_cad: float
    y_cad: float
    rot: float
    layer: str  # "Top" | "Bottom"
    courtyard_w: float
    courtyard_h: float
    pads: list[PcbPad]
    lcsc: str = ""
    locked: bool = False
    description: str = ""
    # Optional asymmetric local CAD bounding box (x0, y0, x1, y1) for edge-origin connectors
    courtyard_box: tuple[float, float, float, float] | None = None
    dnp: bool = False


class PcbBoard:
    """Builder for KiCad 8/9 4-layer starter layout (`.kicad_pcb`, JLC04161H-7628)."""

    def __init__(self, width_mm: float = 100.0, height_mm: float = 76.0) -> None:
        self.w = float(width_mm)
        self.h = float(height_mm)
        self.nets: dict[str, int] = {"": 0}
        self.footprints: list[PcbFootprint] = []
        self.mounting_holes: list[tuple[str, float, float, float, float]] = []
        self.keepout_zones: list[dict[str, Any]] = []
        self.pour_zones: list[dict[str, Any]] = []
        self.silkscreen_texts: list[tuple[float, float, str, float, str]] = []
        self.user_comments: list[tuple[float, float, str, float]] = []

    def add_net(self, name: str) -> int:
        if name not in self.nets:
            self.nets[name] = len(self.nets)
        return self.nets[name]

    def y_kicad(self, y_cad: float) -> float:
        """Convert CAD Cartesian Y (0=South, H=North) to KiCad PCB Y (0=North, H=South)."""
        return round(self.h - y_cad, 3)

    def add_footprint(self, fp: PcbFootprint) -> None:
        for p in fp.pads:
            if p.net:
                self.add_net(p.net)
        self.footprints.append(fp)

    def add_mounting_hole(
        self,
        ref: str,
        x_cad: float,
        y_cad: float,
        drill_mm: float = 3.2,
        courtyard_d_mm: float = 6.5,
    ) -> None:
        self.mounting_holes.append((ref, x_cad, y_cad, drill_mm, courtyard_d_mm))

    def add_keepout_zone(
        self,
        name: str,
        layers: list[str],
        pts_cad: list[tuple[float, float]],
        *,
        no_tracks: bool = True,
        no_vias: bool = True,
        no_pads: bool = False,
        no_pour: bool = True,
    ) -> None:
        self.keepout_zones.append(
            {
                "name": name,
                "layers": layers,
                "pts": pts_cad,
                "tracks": "not_allowed" if no_tracks else "allowed",
                "vias": "not_allowed" if no_vias else "allowed",
                "pads": "not_allowed" if no_pads else "allowed",
                "copperpour": "not_allowed" if no_pour else "allowed",
            }
        )

    def add_pour_zone(
        self,
        net_name: str,
        layer: str,
        pts_cad: list[tuple[float, float]],
        priority: int = 0,
    ) -> None:
        self.add_net(net_name)
        self.pour_zones.append(
            {
                "net": net_name,
                "layer": layer,
                "pts": pts_cad,
                "priority": priority,
            }
        )

    def add_silk_text(
        self, x_cad: float, y_cad: float, text: str, size: float = 1.2, layer: str = "F.SilkS"
    ) -> None:
        self.silkscreen_texts.append((x_cad, y_cad, text, size, layer))

    def add_comment(self, x_cad: float, y_cad: float, text: str, size: float = 1.2) -> None:
        self.user_comments.append((x_cad, y_cad, text, size))

    def render(self) -> str:
        """Render complete valid KiCad 8/9 4-layer `.kicad_pcb` S-expression file."""
        lines: list[str] = [
            "(kicad_pcb",
            f"  (version {KICAD_PCB_VERSION})",
            f"  (generator {q(GENERATOR_NAME)})",
            f"  (generator_version {q(GENERATOR_VERSION)})",
            "  (general (thickness 1.6) (legacy_teardrops no))",
            '  (paper "A4")',
            "  (layers",
            '    (0 "F.Cu" signal)',
            '    (1 "In1.Cu" power "GND_PLANE")',
            '    (2 "In2.Cu" power "PWR_PLANE")',
            '    (31 "B.Cu" signal)',
            '    (32 "B.Adhes" user "B.Adhesive")',
            '    (33 "F.Adhes" user "F.Adhesive")',
            '    (34 "B.Paste" user)',
            '    (35 "F.Paste" user)',
            '    (36 "B.SilkS" user "B.Silkscreen")',
            '    (37 "F.SilkS" user "F.Silkscreen")',
            '    (38 "B.Mask" user)',
            '    (39 "F.Mask" user)',
            '    (40 "Dwgs.User" user "User.Drawings")',
            '    (41 "Cmts.User" user "User.Comments")',
            '    (42 "Eco1.User" user "User.Eco1")',
            '    (43 "Eco2.User" user "User.Eco2")',
            '    (44 "Edge.Cuts" user)',
            '    (45 "Margin" user)',
            '    (46 "B.CrtYd" user "B.Courtyard")',
            '    (47 "F.CrtYd" user "F.Courtyard")',
            '    (48 "B.Fab" user)',
            '    (49 "F.Fab" user)',
            "  )",
            "  (setup",
            "    (stackup",
            '      (layer "F.SilkS" (type "Top Silk Screen"))',
            '      (layer "F.Paste" (type "Top Solder Paste"))',
            '      (layer "F.Mask" (type "Top Solder Mask") (thickness 0.015) (epsilon_r 3.8))',
            '      (layer "F.Cu" (type "copper") (thickness 0.035))',
            '      (layer "dielectric 1" (type "prepreg") (thickness 0.2104) (material "FR4-7628") (epsilon_r 4.4) (loss_tangent 0.02))',
            '      (layer "In1.Cu" (type "copper") (thickness 0.0152))',
            '      (layer "dielectric 2" (type "core") (thickness 1.065) (material "FR4-Core") (epsilon_r 4.5) (loss_tangent 0.02))',
            '      (layer "In2.Cu" (type "copper") (thickness 0.0152))',
            '      (layer "dielectric 3" (type "prepreg") (thickness 0.2104) (material "FR4-7628") (epsilon_r 4.4) (loss_tangent 0.02))',
            '      (layer "B.Cu" (type "copper") (thickness 0.035))',
            '      (layer "B.Mask" (type "Bottom Solder Mask") (thickness 0.015) (epsilon_r 3.8))',
            '      (layer "B.Paste" (type "Bottom Solder Paste"))',
            '      (layer "B.SilkS" (type "Bottom Silk Screen"))',
            "      (copper_finish \"ENIG\")",
            "      (dielectric_constraints yes)",
            "    )",
            "    (pad_to_mask_clearance 0.05)",
            "    (allow_soldermask_bridges_in_footprints no)",
            "  )",
        ]

        # Net table
        for net_name, nid in sorted(self.nets.items(), key=lambda kv: kv[1]):
            lines.append(f"  (net {nid} {q(net_name)})")

        # Exact closed rectangular Edge.Cuts outline (100.0 x 76.0 mm)
        corners = [(0.0, 0.0), (self.w, 0.0), (self.w, self.h), (0.0, self.h)]
        for i in range(4):
            x1, y1 = corners[i]
            x2, y2 = corners[(i + 1) % 4]
            uid = det_uuid(f"edge:{i}")
            lines.append(
                f"  (gr_line (start {fmt(x1)} {fmt(y1)}) (end {fmt(x2)} {fmt(y2)}) "
                f'(stroke (width 0.15) (type solid)) (layer "Edge.Cuts") (uuid {q(uid)}))'
            )

        # Silkscreen texts & user comments
        for idx, (xc, yc, txt, sz, lyr) in enumerate(self.silkscreen_texts):
            uid = det_uuid(f"silktxt:{idx}:{txt}")
            lines.append(
                f"  (gr_text {q(txt)} (at {fmt(xc)} {fmt(self.y_kicad(yc))} 0) "
                f"(layer {q(lyr)}) (uuid {q(uid)}) "
                f"(effects (font (size {fmt(sz)} {fmt(sz)}) (thickness {fmt(max(0.15, sz * 0.15))}))))"
            )
        for idx, (xc, yc, txt, sz) in enumerate(self.user_comments):
            uid = det_uuid(f"cmttxt:{idx}:{txt}")
            lines.append(
                f"  (gr_text {q(txt)} (at {fmt(xc)} {fmt(self.y_kicad(yc))} 0) "
                f'(layer "Cmts.User") (uuid {q(uid)}) '
                f"(effects (font (size {fmt(sz)} {fmt(sz)}) (thickness 0.15))))"
            )

        # 4x M3 Mounting Holes (3.2mm drill, 6.5mm courtyard, chassis/PE ring)
        for ref, xc, yc, drill_mm, crtyd_d in self.mounting_holes:
            yk = self.y_kicad(yc)
            fuid = det_uuid(f"mh:{ref}")
            puid = det_uuid(f"mhpad:{ref}")
            cuid = det_uuid(f"mhcrt:{ref}")
            r_crt = crtyd_d / 2.0
            pe_nid = self.add_net("PE_CHASSIS")
            lines.append(
                f'  (footprint "MountingHole:MountingHole_3.2mm_M3_Pad" (layer "F.Cu") '
                f"(at {fmt(xc)} {fmt(yk)} 0) (locked yes) (uuid {q(fuid)})"
            )
            lines.append(
                f'    (property "Reference" {q(ref)} (at 0 {fmt(-r_crt - 1.0)} 0) '
                '(layer "F.SilkS") (effects (font (size 1.0 1.0) (thickness 0.15))))'
            )
            lines.append(
                '    (property "Value" "M3_3.2mm_PE" (at 0 '
                f'{fmt(r_crt + 1.0)} 0) (layer "F.Fab") (effects (font (size 1.0 1.0) (thickness 0.15))))'
            )
            lines.append(
                f"    (fp_circle (center 0 0) (end {fmt(r_crt)} 0) "
                f'(stroke (width 0.05) (type solid)) (fill none) (layer "F.CrtYd") (uuid {q(cuid)}))'
            )
            lines.append(
                f'    (pad "1" thru_hole circle (at 0 0) (size 5.5 5.5) '
                f'(drill {fmt(drill_mm)}) (layers "*.Cu" "*.Mask") '
                f'(net {pe_nid} "PE_CHASSIS") (uuid {q(puid)}))'
            )
            lines.append("  )")

        # Placed component footprints
        for fp in self.footprints:
            yk = self.y_kicad(fp.y_cad)
            cu_layer = "F.Cu" if fp.layer == "Top" else "B.Cu"
            silk_layer = "F.SilkS" if fp.layer == "Top" else "B.SilkS"
            fab_layer = "F.Fab" if fp.layer == "Top" else "B.Fab"
            crt_layer = "F.CrtYd" if fp.layer == "Top" else "B.CrtYd"
            mask_layer = "F.Mask" if fp.layer == "Top" else "B.Mask"
            paste_layer = "F.Paste" if fp.layer == "Top" else "B.Paste"
            fuid = det_uuid(f"fp:{fp.ref}")
            lock_str = " (locked yes)" if fp.locked else ""
            lines.append(
                f"  (footprint {q(fp.fp_id)} (layer {q(cu_layer)}) "
                f"(at {fmt(fp.x_cad)} {fmt(yk)} {fmt(fp.rot)}){lock_str} (uuid {q(fuid)})"
            )
            if fp.dnp:
                lines.append("    (attr smd dnp)")
            if fp.courtyard_box is not None:
                bx0, by0, bx1, by1 = fp.courtyard_box
                # Convert CAD local (+Y up) box to KiCad local (+Y down)
                kx0, kx1 = bx0, bx1
                ky0, ky1 = -by1, -by0
            else:
                kx0, kx1 = -fp.courtyard_w / 2.0, fp.courtyard_w / 2.0
                ky0, ky1 = -fp.courtyard_h / 2.0, fp.courtyard_h / 2.0
            cx_mid = (kx0 + kx1) / 2.0
            lines.append(
                f'    (property "Reference" {q(fp.ref)} (at {fmt(cx_mid)} {fmt(ky0 - 0.8)} 0) '
                f"(layer {q(silk_layer)}) (effects (font (size 0.85 0.85) (thickness 0.14))))"
            )
            lines.append(
                f'    (property "Value" {q(fp.value)} (at {fmt(cx_mid)} {fmt(ky1 + 0.8)} 0) '
                f"(layer {q(fab_layer)}) (effects (font (size 0.75 0.75) (thickness 0.12))))"
            )
            if fp.lcsc:
                lines.append(
                    f'    (property "LCSC" {q(fp.lcsc)} (at {fmt(cx_mid)} {fmt((ky0 + ky1) / 2.0)} 0) '
                    f"(layer {q(fab_layer)}) (hide yes) (effects (font (size 0.8 0.8))))"
                )
            crt_uid = det_uuid(f"fpcrt:{fp.ref}")
            lines.append(
                f"    (fp_rect (start {fmt(kx0)} {fmt(ky0)}) (end {fmt(kx1)} {fmt(ky1)}) "
                f"(stroke (width 0.05) (type solid)) (fill none) (layer {q(crt_layer)}) (uuid {q(crt_uid)}))"
            )
            fab_uid = det_uuid(f"fpfab:{fp.ref}")
            lines.append(
                f"    (fp_rect (start {fmt(kx0 + 0.15)} {fmt(ky0 + 0.15)}) "
                f"(end {fmt(kx1 - 0.15)} {fmt(ky1 - 0.15)}) "
                f"(stroke (width 0.12) (type solid)) (fill none) (layer {q(fab_layer)}) (uuid {q(fab_uid)}))"
            )
            for pidx, pad in enumerate(fp.pads):
                puid = det_uuid(f"fppad:{fp.ref}:{pad.num}:{pidx}")
                if pad.npth:
                    ptype = "np_thru_hole"
                    lyrs = '"*.Cu" "*.Mask"'
                elif pad.drill > 0:
                    ptype = "thru_hole"
                    lyrs = '"*.Cu" "*.Mask"'
                else:
                    ptype = "smd"
                    lyrs = f"{q(cu_layer)} {q(paste_layer)} {q(mask_layer)}"
                drill_s = f" (drill {fmt(pad.drill)})" if pad.drill > 0 else ""
                nid = self.nets.get(pad.net, 0)
                net_s = f" (net {nid} {q(pad.net)})" if pad.net and not pad.npth else ""
                lines.append(
                    f"    (pad {q(pad.num)} {ptype} {pad.shape} "
                    f"(at {fmt(pad.dx)} {fmt(-pad.dy)}) (size {fmt(pad.w)} {fmt(pad.h)})"
                    f"{drill_s} (layers {lyrs}){net_s} (uuid {q(puid)}))"
                )
            lines.append("  )")

        # Copper Keepout Zones (RF launch & PE earth surge moat)
        for z in self.keepout_zones:
            zuid = det_uuid(f"keepout:{z['name']}")
            lyrs_str = " ".join(q(ly) for ly in z["layers"])
            pts_str = " ".join(f"(xy {fmt(x)} {fmt(self.y_kicad(y))})" for x, y in z["pts"])
            lines.append(
                f'  (zone (net 0) (net_name "") (layers {lyrs_str}) (uuid {q(zuid)}) (name {q(z["name"])})'
            )
            lines.append("    (hatch edge 0.5)")
            lines.append(
                f"    (keepout (tracks {z['tracks']}) (vias {z['vias']}) "
                f"(pads {z['pads']}) (copperpour {z['copperpour']}) (footprints allowed))"
            )
            lines.append(f"    (polygon (pts {pts_str}))")
            lines.append("  )")

        # Reference Copper Pour Zones (unfilled templates for KiCad 'B' fill after interactive routing)
        for z in self.pour_zones:
            nid = self.nets.get(z["net"], 0)
            zuid = det_uuid(f"pour:{z['layer']}:{z['net']}:{z['priority']}")
            pts_str = " ".join(f"(xy {fmt(x)} {fmt(self.y_kicad(y))})" for x, y in z["pts"])
            lines.append(
                f"  (zone (net {nid}) (net_name {q(z['net'])}) (layer {q(z['layer'])}) "
                f"(uuid {q(zuid)}) (name {q(z['layer'] + '_' + z['net'])})"
            )
            lines.append(f"    (priority {z['priority']})")
            lines.append("    (hatch edge 0.5)")
            lines.append("    (connect_pads (clearance 0.25))")
            lines.append("    (min_thickness 0.2)")
            lines.append("    (fill (thermal_gap 0.3) (thermal_bridge_width 0.35))")
            lines.append(f"    (polygon (pts {pts_str}))")
            lines.append("  )")

        lines.append(")")
        return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# KiCad 8/9 Project File (`.kicad_pro`) Builder
# ---------------------------------------------------------------------------

def build_kicad_pro(
    *,
    project_filename: str,
    sheets: list[tuple[str, str]],
    netclass_assignments: dict[str, str],
) -> dict[str, Any]:
    """Return a valid KiCad 8/9 `.kicad_pro` JSON dict with all 8 industrial 4L netclasses."""
    classes = [
        {
            "name": "Default",
            "clearance": 0.15,
            "track_width": 0.20,
            "via_diameter": 0.60,
            "via_drill": 0.30,
            "microvia_diameter": 0.30,
            "microvia_drill": 0.15,
            "diff_pair_width": 0.20,
            "diff_pair_gap": 0.20,
            "diff_pair_via_gap": 0.25,
            "bus_width": 12.0,
            "color": "",
            "priority": 2147483647,
        },
        {
            "name": "POWER_VIN",
            "clearance": 0.40,
            "track_width": 1.00,
            "via_diameter": 0.80,
            "via_drill": 0.40,
            "microvia_diameter": 0.30,
            "microvia_drill": 0.15,
            "diff_pair_width": 0.50,
            "diff_pair_gap": 0.40,
            "diff_pair_via_gap": 0.40,
            "bus_width": 12.0,
            "color": "rgba(220, 38, 38, 1.0)",
            "priority": 1,
        },
        {
            "name": "POWER_3V8_4G",
            "clearance": 0.25,
            "track_width": 1.20,
            "via_diameter": 0.80,
            "via_drill": 0.40,
            "microvia_diameter": 0.30,
            "microvia_drill": 0.15,
            "diff_pair_width": 0.50,
            "diff_pair_gap": 0.25,
            "diff_pair_via_gap": 0.30,
            "bus_width": 12.0,
            "color": "rgba(234, 88, 12, 1.0)",
            "priority": 2,
        },
        {
            "name": "RF_50OHM",
            "clearance": 0.30,
            "track_width": 0.35,
            "via_diameter": 0.60,
            "via_drill": 0.30,
            "microvia_diameter": 0.30,
            "microvia_drill": 0.15,
            "diff_pair_width": 0.35,
            "diff_pair_gap": 0.30,
            "diff_pair_via_gap": 0.30,
            "bus_width": 12.0,
            "color": "rgba(147, 51, 234, 1.0)",
            "priority": 3,
        },
        {
            "name": "USB_90OHM_DIFF",
            "clearance": 0.20,
            "track_width": 0.30,
            "via_diameter": 0.60,
            "via_drill": 0.30,
            "microvia_diameter": 0.30,
            "microvia_drill": 0.15,
            "diff_pair_width": 0.30,
            "diff_pair_gap": 0.13,
            "diff_pair_via_gap": 0.25,
            "bus_width": 12.0,
            "color": "rgba(37, 99, 235, 1.0)",
            "priority": 4,
        },
        {
            "name": "RMII_50OHM",
            "clearance": 0.20,
            "track_width": 0.35,
            "via_diameter": 0.60,
            "via_drill": 0.30,
            "microvia_diameter": 0.30,
            "microvia_drill": 0.15,
            "diff_pair_width": 0.20,
            "diff_pair_gap": 0.20,
            "diff_pair_via_gap": 0.25,
            "bus_width": 12.0,
            "color": "rgba(8, 145, 178, 1.0)",
            "priority": 5,
        },
        {
            "name": "CAN_120OHM_DIFF",
            "clearance": 0.25,
            "track_width": 0.20,
            "via_diameter": 0.60,
            "via_drill": 0.30,
            "microvia_diameter": 0.30,
            "microvia_drill": 0.15,
            "diff_pair_width": 0.18,
            "diff_pair_gap": 0.25,
            "diff_pair_via_gap": 0.30,
            "bus_width": 12.0,
            "color": "rgba(22, 163, 74, 1.0)",
            "priority": 6,
        },
        {
            "name": "RS485_120OHM_DIFF",
            "clearance": 0.30,
            "track_width": 0.22,
            "via_diameter": 0.60,
            "via_drill": 0.30,
            "microvia_diameter": 0.30,
            "microvia_drill": 0.15,
            "diff_pair_width": 0.20,
            "diff_pair_gap": 0.25,
            "diff_pair_via_gap": 0.30,
            "bus_width": 12.0,
            "color": "rgba(202, 138, 4, 1.0)",
            "priority": 7,
        },
    ]

    netclass_patterns = [
        {"netclass": "POWER_VIN", "pattern": "VIN_*"},
        {"netclass": "POWER_VIN", "pattern": "PE_EARTH"},
        {"netclass": "POWER_3V8_4G", "pattern": "+3V8_4G*"},
        {"netclass": "RF_50OHM", "pattern": "RF_*"},
        {"netclass": "USB_90OHM_DIFF", "pattern": "USB_*_D*"},
        {"netclass": "RMII_50OHM", "pattern": "RMII_*"},
        {"netclass": "RMII_50OHM", "pattern": "ETH_MDI*"},
        {"netclass": "CAN_120OHM_DIFF", "pattern": "CAN_*"},
        {"netclass": "RS485_120OHM_DIFF", "pattern": "RS485_*"},
    ]

    return {
        "board": {
            "3dviewports": [],
            "design_settings": {
                "defaults": {
                    "board_outline_line_width": 0.15,
                    "copper_line_width": 0.20,
                    "copper_text_size_h": 1.5,
                    "copper_text_size_v": 1.5,
                    "copper_text_thickness": 0.3,
                    "silk_line_width": 0.15,
                    "silk_text_size_h": 1.0,
                    "silk_text_size_v": 1.0,
                    "silk_text_thickness": 0.15,
                },
                "rules": {
                    "min_clearance": 0.127,
                    "min_copper_edge_clearance": 0.30,
                    "min_hole_clearance": 0.25,
                    "min_hole_to_hole": 0.30,
                    "min_silk_clearance": 0.10,
                    "min_through_hole_diameter": 0.30,
                    "min_track_width": 0.127,
                    "min_via_annular_width": 0.125,
                    "min_via_diameter": 0.45,
                    "solder_mask_clearance": 0.05,
                    "solder_mask_min_width": 0.10,
                },
                "track_widths": [0.15, 0.20, 0.30, 0.35, 0.50, 0.80, 1.00, 1.20],
                "via_dimensions": [
                    {"diameter": 0.45, "drill": 0.20},
                    {"diameter": 0.60, "drill": 0.30},
                    {"diameter": 0.80, "drill": 0.40},
                ],
            },
            "layer_presets": [],
        },
        "meta": {
            "filename": project_filename,
            "version": 1,
        },
        "net_settings": {
            "classes": classes,
            "meta": {"version": 3},
            "net_colors": None,
            "netclass_assignments": netclass_assignments,
            "netclass_patterns": netclass_patterns,
        },
        "pcbnew": {
            "last_paths": {"gencad": "", "idf": "", "netlist": "", "specctra_dsn": "", "step": ""},
            "page_layout_descr_file": "",
        },
        "schematic": {
            "drawing": {
                "default_line_thickness": 6.0,
                "default_text_size": 50.0,
                "pin_symbol_size": 25.0,
            },
            "legacy_lib_dir": "",
            "meta": {"version": 1},
        },
        "sheets": [[suuid, sname] for suuid, sname in sheets],
        "text_variables": {
            "BOARD_REV": "Rev A",
            "STACKUP": "JLC04161H-7628 4L 1.6mm",
            "PROJECT": "RWC Industrial Node-1",
        },
    }
