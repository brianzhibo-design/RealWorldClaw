#!/usr/bin/env python3
"""Parametric IPC-7351 / datasheet footprint geometry library for RWC Industrial Node-1.

Edge-mounted connectors use their board-edge datum as local origin (0, 0) so footprint
placement coordinates match `specs/pinmap_and_bom.json` edge_connectors to 0.000 mm while
all pads and courtyards extend strictly inward onto the 100.0 x 76.0 mm PCB.
"""
from __future__ import annotations

from dataclasses import dataclass

from kicad_sexpr import PcbPad


@dataclass(frozen=True)
class FootprintGeom:
    """Nominal footprint courtyard and pad definitions (local CAD coords: +Y up)."""

    courtyard_w: float
    courtyard_h: float
    pads: list[PcbPad]
    edge_launch: bool = False
    # Optional asymmetric local CAD bounding box (x0, y0, x1, y1) for edge-origin connectors
    courtyard_box: tuple[float, float, float, float] | None = None


def make_two_pin_smd(
    pad_span_x: float,
    pad_w: float,
    pad_h: float,
    cw: float,
    ch: float,
) -> FootprintGeom:
    hx = pad_span_x / 2.0
    return FootprintGeom(
        courtyard_w=cw,
        courtyard_h=ch,
        pads=[
            PcbPad("1", -hx, 0.0, pad_w, pad_h),
            PcbPad("2", hx, 0.0, pad_w, pad_h),
        ],
    )


def make_soic(
    pin_count: int,
    pitch: float,
    row_span_x: float,
    pad_w: float,
    pad_h: float,
    cw: float,
    ch: float,
    ep_size: tuple[float, float] | None = None,
) -> FootprintGeom:
    half = pin_count // 2
    pads: list[PcbPad] = []
    hx = row_span_x / 2.0
    y_top = ((half - 1) / 2.0) * pitch
    for i in range(half):
        pads.append(PcbPad(str(i + 1), -hx, round(y_top - i * pitch, 3), pad_w, pad_h))
    for i in range(half):
        pads.append(PcbPad(str(half + i + 1), hx, round(-y_top + i * pitch, 3), pad_w, pad_h))
    if ep_size is not None:
        pads.append(PcbPad(str(pin_count + 1), 0.0, 0.0, ep_size[0], ep_size[1]))
    return FootprintGeom(courtyard_w=cw, courtyard_h=ch, pads=pads)


def make_qfn(
    pin_count: int,
    pitch: float,
    pad_span: float,
    pad_len: float,
    pad_w: float,
    body_size: float,
    ep_size: float,
) -> FootprintGeom:
    per_side = pin_count // 4
    hs = pad_span / 2.0
    start = ((per_side - 1) / 2.0) * pitch
    pads: list[PcbPad] = []
    pin = 1
    for i in range(per_side):
        pads.append(PcbPad(str(pin), -hs, round(start - i * pitch, 3), pad_len, pad_w))
        pin += 1
    for i in range(per_side):
        pads.append(PcbPad(str(pin), round(-start + i * pitch, 3), -hs, pad_w, pad_len))
        pin += 1
    for i in range(per_side):
        pads.append(PcbPad(str(pin), hs, round(-start + i * pitch, 3), pad_len, pad_w))
        pin += 1
    for i in range(per_side):
        pads.append(PcbPad(str(pin), round(start - i * pitch, 3), hs, pad_w, pad_len))
        pin += 1
    if ep_size > 0:
        pads.append(PcbPad(str(pin), 0.0, 0.0, ep_size, ep_size))
    cw = round(body_size + 0.8, 2)
    return FootprintGeom(courtyard_w=cw, courtyard_h=cw, pads=pads)


def make_bga_24() -> FootprintGeom:
    """TFBGA-24 (6x8mm) PSRAM footprint (5x5 ball grid minus center)."""
    pads: list[PcbPad] = []
    idx = 1
    for r in range(5):
        for c in range(5):
            if r == 2 and c == 2:
                continue
            dx = round((c - 2) * 1.0, 3)
            dy = round((2 - r) * 1.0, 3)
            pads.append(PcbPad(str(idx), dx, dy, 0.45, 0.45, shape="circle"))
            idx += 1
    return FootprintGeom(courtyard_w=6.6, courtyard_h=8.6, pads=pads)


def make_header_1xn(n: int, pitch: float = 2.54, drill: float = 1.0) -> FootprintGeom:
    pads: list[PcbPad] = []
    x0 = -((n - 1) / 2.0) * pitch
    for i in range(n):
        shape = "rect" if i == 0 else "circle"
        pads.append(PcbPad(str(i + 1), round(x0 + i * pitch, 3), 0.0, 1.7, 1.7, shape=shape, drill=drill))
    return FootprintGeom(courtyard_w=round(n * pitch + 0.6, 2), courtyard_h=round(pitch + 0.8, 2), pads=pads)


# ---------------------------------------------------------------------------
# Edge-Origin Connectors (Origin (0, 0) = exact PCB edge datum)
# North-edge connectors extend downward in CAD local Y: y in [-depth_y, 0.0]
# South-edge connectors extend upward in CAD local Y:   y in [0.0, +depth_y]
# ---------------------------------------------------------------------------

def make_terminal_3p_381_north() -> FootprintGeom:
    """North-edge 3.81mm 3P flanged green power header (18.6 x 9.2 mm)."""
    pads = [
        PcbPad("1", -3.81, -4.6, 2.2, 2.2, shape="rect", drill=1.3),
        PcbPad("2", 0.0, -4.6, 2.2, 2.2, shape="circle", drill=1.3),
        PcbPad("3", 3.81, -4.6, 2.2, 2.2, shape="circle", drill=1.3),
        PcbPad("M1", -7.62, -4.6, 2.8, 2.8, shape="circle", drill=2.0, npth=True),
        PcbPad("M2", 7.62, -4.6, 2.8, 2.8, shape="circle", drill=2.0, npth=True),
    ]
    return FootprintGeom(
        courtyard_w=18.6,
        courtyard_h=9.2,
        pads=pads,
        edge_launch=True,
        courtyard_box=(-9.3, -9.2, 9.3, 0.0),
    )


def make_terminal_2x4_381_smt_north() -> FootprintGeom:
    """North-edge 2x4P (8P) 3.81mm SMT gull-wing header (16.4 x 12.0 mm, zero B.Cu protrusion)."""
    pads: list[PcbPad] = []
    xs = [-5.715, -1.905, 1.905, 5.715]
    # Pure SMD gull-wing pads on F.Cu so bottom-mounted J_SIM/J_TF clear completely!
    for idx, x in enumerate(xs):
        pads.append(PcbPad(str(idx + 1), x, -4.2, 1.8, 3.0))
    for idx, x in enumerate(xs):
        pads.append(PcbPad(str(idx + 5), x, -9.2, 1.8, 3.0))
    return FootprintGeom(
        courtyard_w=16.4,
        courtyard_h=12.0,
        pads=pads,
        edge_launch=True,
        courtyard_box=(-8.2, -12.0, 8.2, 0.0),
    )


def make_rj45_magnetics_north() -> FootprintGeom:
    """North-edge HR911105A RJ45 integrated magnetics jack (16.0 x 21.5 mm)."""
    pads: list[PcbPad] = []
    for i in range(8):
        dx = round(-4.445 + i * 1.27, 3)
        dy = -13.0 if i % 2 == 0 else -15.54
        pads.append(PcbPad(str(i + 1), dx, dy, 1.5, 1.5, shape="circle", drill=0.9))
    for i, dx in enumerate((-5.715, -3.175, 3.175, 5.715), start=9):
        pads.append(PcbPad(str(i), dx, -18.5, 1.5, 1.5, shape="circle", drill=0.9))
    pads.append(PcbPad("SH1", -7.75, -10.0, 2.4, 2.4, shape="circle", drill=1.6))
    pads.append(PcbPad("SH2", 7.75, -10.0, 2.4, 2.4, shape="circle", drill=1.6))
    return FootprintGeom(
        courtyard_w=16.0,
        courtyard_h=21.5,
        pads=pads,
        edge_launch=True,
        courtyard_box=(-8.0, -21.5, 8.0, 0.0),
    )


def make_usb_a_vertical_north() -> FootprintGeom:
    """North-edge 90-deg vertical-slot USB-A Host receptacle (6.8 x 14.0 mm)."""
    pads = [
        PcbPad("1", -1.5, -10.8, 1.4, 1.4, shape="rect", drill=0.85),
        PcbPad("2", -0.5, -8.8, 1.4, 1.4, shape="circle", drill=0.85),
        PcbPad("3", 0.5, -10.8, 1.4, 1.4, shape="circle", drill=0.85),
        PcbPad("4", 1.5, -8.8, 1.4, 1.4, shape="circle", drill=0.85),
        PcbPad("SH1", -2.9, -6.0, 2.2, 2.2, shape="oval", drill=1.6),
        PcbPad("SH2", 2.9, -6.0, 2.2, 2.2, shape="oval", drill=1.6),
    ]
    return FootprintGeom(
        courtyard_w=6.8,
        courtyard_h=14.0,
        pads=pads,
        edge_launch=True,
        courtyard_box=(-3.4, -14.0, 3.4, 0.0),
    )


def make_nano_sim_north_bottom() -> FootprintGeom:
    """North-edge B.Cu Nano-SIM push-push slot (12.6 x 14.5 mm)."""
    pads = [
        PcbPad("C1", -2.54, -5.0, 1.0, 1.4),
        PcbPad("C2", -2.54, -7.5, 1.0, 1.4),
        PcbPad("C3", -2.54, -10.0, 1.0, 1.4),
        PcbPad("C5", 2.54, -5.0, 1.0, 1.4),
        PcbPad("C6", 2.54, -7.5, 1.0, 1.4),
        PcbPad("C7", 2.54, -10.0, 1.0, 1.4),
        PcbPad("CD", 4.5, -12.5, 1.2, 1.4),
        PcbPad("SH1", -5.6, -2.5, 1.4, 1.6),
        PcbPad("SH2", 5.6, -2.5, 1.4, 1.6),
    ]
    return FootprintGeom(
        courtyard_w=12.6,
        courtyard_h=14.5,
        pads=pads,
        edge_launch=True,
        courtyard_box=(-6.3, -14.5, 6.3, 0.0),
    )


def make_microsd_north_bottom() -> FootprintGeom:
    """North-edge B.Cu TF-01A MicroSD push-push slot (14.8 x 15.2 mm)."""
    pads: list[PcbPad] = []
    for i in range(8):
        dx = round(-3.85 + i * 1.1, 3)
        pads.append(PcbPad(str(i + 1), dx, -13.6, 0.75, 1.6))
    pads.append(PcbPad("CD", 5.5, -13.6, 0.9, 1.6))
    pads.append(PcbPad("SH1", -6.8, -3.0, 1.6, 1.8))
    pads.append(PcbPad("SH2", 6.8, -3.0, 1.6, 1.8))
    return FootprintGeom(
        courtyard_w=14.8,
        courtyard_h=15.2,
        pads=pads,
        edge_launch=True,
        courtyard_box=(-7.4, -15.2, 7.4, 0.0),
    )


def make_sma_edge_south() -> FootprintGeom:
    """South-edge 50-ohm edge-launch SMA female jack (8.0 x 4.5 mm)."""
    pads = [
        PcbPad("1", 0.0, 2.2, 0.9, 3.8),  # Center 50-ohm launch pad
        PcbPad("2", -2.54, 2.2, 2.0, 3.8),  # GND wing L
        PcbPad("3", 2.54, 2.2, 2.0, 3.8),  # GND wing R
    ]
    return FootprintGeom(
        courtyard_w=8.0,
        courtyard_h=4.5,
        pads=pads,
        edge_launch=True,
        courtyard_box=(-4.0, 0.0, 4.0, 4.5),
    )


def make_usb_c_16p_south() -> FootprintGeom:
    """South-edge TYPE-C-31-M-12 16-pin USB-C receptacle (9.0 x 7.35 mm)."""
    pads: list[PcbPad] = [
        PcbPad("SH1", -4.32, 1.5, 1.6, 1.6, shape="circle", drill=0.85),
        PcbPad("SH2", 4.32, 1.5, 1.6, 1.6, shape="circle", drill=0.85),
        PcbPad("SH3", -4.32, 5.2, 1.6, 1.6, shape="circle", drill=0.85),
        PcbPad("SH4", 4.32, 5.2, 1.6, 1.6, shape="circle", drill=0.85),
    ]
    pin_names = ["A1B12", "A4B9", "B8", "A5", "B7", "A6", "A7", "B6", "A8", "B5", "B4A9", "B1A12"]
    for i, pname in enumerate(pin_names):
        dx = round((i - 5.5) * 0.55, 3)
        pads.append(PcbPad(pname, dx, 6.2, 0.32, 1.35))
    return FootprintGeom(
        courtyard_w=9.0,
        courtyard_h=7.35,
        pads=pads,
        edge_launch=True,
        courtyard_box=(-4.5, 0.0, 4.5, 7.35),
    )


def make_tactile_side_south() -> FootprintGeom:
    """South-edge TS-1187A right-angle tactile switch (4.8 x 4.5 mm)."""
    pads = [
        PcbPad("1", -1.8, 3.2, 1.0, 1.2),
        PcbPad("2", 1.8, 3.2, 1.0, 1.2),
        PcbPad("SH1", -2.0, 1.2, 1.0, 1.2),
        PcbPad("SH2", 2.0, 1.2, 1.0, 1.2),
    ]
    return FootprintGeom(
        courtyard_w=4.8,
        courtyard_h=4.5,
        pads=pads,
        edge_launch=True,
        courtyard_box=(-2.4, 0.0, 2.4, 4.5),
    )


def make_led_lightpipe_south() -> FootprintGeom:
    """South-edge 0603 LED + 2.0mm right-angle light-pipe footprint (2.0 x 3.5 mm)."""
    pads = [
        PcbPad("1", 0.0, 1.2, 1.0, 0.85),  # Anode
        PcbPad("2", 0.0, 2.8, 1.0, 0.85),  # Cathode
    ]
    return FootprintGeom(
        courtyard_w=2.0,
        courtyard_h=3.5,
        pads=pads,
        edge_launch=True,
        courtyard_box=(-1.0, 0.0, 1.0, 3.5),
    )


def make_minipcie_52p_vertical() -> FootprintGeom:
    """52-pin PCIE-52P80H Mini-PCIe connector oriented vertically at East end (x=89.5, y=31.0)."""
    pads: list[PcbPad] = []
    # 26 odd pins (West row, dx=-2.2) + 26 even pins (East row, dx=+2.2), pitch 0.8mm along Y
    for idx in range(26):
        dy = round(-10.0 + idx * 0.8, 3)
        pads.append(PcbPad(str(idx * 2 + 1), -2.2, dy, 1.6, 0.5))
        pads.append(PcbPad(str(idx * 2 + 2), 2.2, dy, 1.6, 0.5))
    pads.append(PcbPad("MP1", 0.0, -13.5, 2.0, 2.0, shape="circle", drill=1.5, npth=True))
    pads.append(PcbPad("MP2", 0.0, 13.5, 2.0, 2.0, shape="circle", drill=1.5, npth=True))
    return FootprintGeom(courtyard_w=6.8, courtyard_h=30.0, pads=pads)


def make_ml307c() -> FootprintGeom:
    """ML307C LTE Cat.1 LCC-LGA module (17.7 x 15.8 mm body)."""
    pads: list[PcbPad] = []
    for i in range(14):
        dy = round(6.5 - i * 1.0, 3)
        pads.append(PcbPad(str(i + 1), -8.4, dy, 1.5, 0.65))
        pads.append(PcbPad(str(i + 29), 8.4, -dy, 1.5, 0.65))
    for i in range(14):
        dx = round(-6.5 + i * 1.0, 3)
        pads.append(PcbPad(str(i + 15), dx, -7.4, 0.65, 1.5))
        pads.append(PcbPad(str(i + 43), -dx, 7.4, 0.65, 1.5))
    pads.append(PcbPad("GND_EP", 0.0, 0.0, 6.0, 6.0))
    return FootprintGeom(courtyard_w=18.2, courtyard_h=16.2, pads=pads)


def make_cr1220_holder() -> FootprintGeom:
    """MY-1220-03 CR1220 SMD coin-cell holder (13.6 x 12.6 mm)."""
    pads = [
        PcbPad("1", -6.2, 0.0, 2.2, 2.8),
        PcbPad("2", 6.2, 0.0, 2.2, 2.8),
        PcbPad("3", 0.0, 0.0, 4.6, 4.6, shape="circle"),
    ]
    return FootprintGeom(courtyard_w=14.0, courtyard_h=12.6, pads=pads)


def make_xtal_3225() -> FootprintGeom:
    pads = [
        PcbPad("1", -1.1, -0.85, 1.2, 0.95),
        PcbPad("2", 1.1, -0.85, 1.2, 0.95),
        PcbPad("3", 1.1, 0.85, 1.2, 0.95),
        PcbPad("4", -1.1, 0.85, 1.2, 0.95),
    ]
    return FootprintGeom(courtyard_w=3.8, courtyard_h=3.1, pads=pads)


def make_sot23_n(n: int) -> FootprintGeom:
    if n == 3:
        pads = [
            PcbPad("1", -0.95, -1.1, 0.6, 0.7),
            PcbPad("2", 0.95, -1.1, 0.6, 0.7),
            PcbPad("3", 0.0, 1.1, 0.6, 0.7),
        ]
        return FootprintGeom(courtyard_w=3.2, courtyard_h=3.0, pads=pads)
    if n == 5:
        pads = [
            PcbPad("1", -0.95, -1.3, 0.6, 0.9),
            PcbPad("2", 0.0, -1.3, 0.6, 0.9),
            PcbPad("3", 0.95, -1.3, 0.6, 0.9),
            PcbPad("4", 0.95, 1.3, 0.6, 0.9),
            PcbPad("5", -0.95, 1.3, 0.6, 0.9),
        ]
        return FootprintGeom(courtyard_w=3.4, courtyard_h=3.6, pads=pads)
    pads = [
        PcbPad("1", -0.95, -1.3, 0.6, 0.9),
        PcbPad("2", 0.0, -1.3, 0.6, 0.9),
        PcbPad("3", 0.95, -1.3, 0.6, 0.9),
        PcbPad("4", 0.95, 1.3, 0.6, 0.9),
        PcbPad("5", 0.0, 1.3, 0.6, 0.9),
        PcbPad("6", -0.95, 1.3, 0.6, 0.9),
    ]
    return FootprintGeom(courtyard_w=3.4, courtyard_h=3.6, pads=pads)


def resolve_footprint(fp_name: str, *, designator: str = "") -> FootprintGeom:
    """Resolve any Node-1 BOM footprint name to realistic IPC-7351 pad + courtyard geometry."""
    key = fp_name.upper().strip()
    des = designator.upper().strip()

    # Edge-origin connectors matched by exact designator or footprint name
    if des == "J_PWR" or "3P_FLANGED" in key:
        return make_terminal_3p_381_north()
    if des in ("J_IO", "J_BUS") or "2X4P" in key:
        return make_terminal_2x4_381_smt_north()
    if des == "J_ETH" or "HR911105" in key or "RJ45" in key:
        return make_rj45_magnetics_north()
    if des == "J_USBA" or "VERTICALSLOT" in key or "USB_A" in key:
        return make_usb_a_vertical_north()
    if des == "J_SIM" or "SIM_NANO" in key:
        return make_nano_sim_north_bottom()
    if des == "J_TF" or "TF-01A" in key or "MICROSD" in key:
        return make_microsd_north_bottom()
    if des.startswith("J_SMA") or "SMA_EDGEMOUNT" in key:
        return make_sma_edge_south()
    if des == "J_USBC" or "USB_C" in key:
        return make_usb_c_16p_south()
    if des == "SW_RELOAD" or "TS1187" in key:
        return make_tactile_side_south()
    if des.startswith("LED_") and "LED_0603" in key:
        return make_led_lightpipe_south()
    if des == "J_MPCIE" or "MINIPCIE" in key:
        return make_minipcie_52p_vertical()

    # Active ICs & Modules
    if "QFN-80" in key:
        return make_qfn(80, 0.4, 9.8, 0.75, 0.22, 10.0, 6.2)
    if "QFN-32" in key:
        return make_qfn(32, 0.5, 4.9, 0.75, 0.28, 5.0, 3.2)
    if "TQFN-16" in key or "QFN-16" in key:
        return make_qfn(16, 0.5, 2.9, 0.65, 0.25, 3.0, 1.7)
    if "TFBGA-24" in key:
        return make_bga_24()
    if "QSOP-16" in key:
        return make_soic(16, 0.635, 5.4, 1.4, 0.4, 6.6, 5.2)
    if "VSSOP-10" in key or "MSOP-10" in key:
        return make_soic(10, 0.5, 4.4, 1.2, 0.3, 5.2, 3.4)
    if "SOIC-16" in key or "SOP-16" in key:
        return make_soic(16, 1.27, 5.4, 1.5, 0.6, 6.6, 10.2)
    if "SOP-14" in key:
        return make_soic(14, 1.27, 5.4, 1.5, 0.6, 6.8, 10.4)
    if "ESOP-8" in key:
        return make_soic(8, 1.27, 5.2, 1.5, 0.65, 6.4, 5.2, ep_size=(2.4, 3.2))
    if "SON-8" in key:
        return make_soic(8, 1.27, 4.8, 1.2, 0.6, 5.4, 6.4)
    if "SOIC-8" in key or "SOP-8" in key:
        return make_soic(8, 1.27, 5.2, 1.5, 0.65, 6.4, 5.2)
    if "SOP-4" in key:
        return make_soic(4, 2.54, 6.0, 1.5, 1.1, 7.2, 4.2)
    if "LCC-LGA" in key or "ML307" in key:
        return make_ml307c()
    if "TO-252" in key:
        return FootprintGeom(
            courtyard_w=7.0,
            courtyard_h=9.8,
            pads=[
                PcbPad("1", -2.28, -3.8, 1.2, 2.2),
                PcbPad("2", 0.0, 1.6, 5.6, 5.6),
                PcbPad("3", 2.28, -3.8, 1.2, 2.2),
            ],
        )
    if "SOT-23-6" in key:
        return make_sot23_n(6)
    if "SOT-23-5" in key:
        return make_sot23_n(5)
    if "SOT-23" in key:
        return make_sot23_n(3)

    # Magnetics, Crystals, Protection, Battery, Passives
    if "CR1220" in key:
        return make_cr1220_holder()
    if "CRYSTAL" in key or "3225" in key:
        return make_xtal_3225()
    if "CHOKE" in key or "7.0X6.0" in key:
        return make_soic(4, 2.8, 5.8, 1.8, 1.4, 7.4, 6.4)
    if "0630" in key or "6.6X7.0" in key:
        return make_two_pin_smd(5.4, 2.0, 3.2, 7.4, 7.2)
    if "0420" in key or "4.2X4.4" in key:
        return make_two_pin_smd(3.4, 1.4, 2.2, 4.8, 4.6)
    if "CP_ELEC" in key or "6.3X7.7" in key:
        return make_two_pin_smd(5.2, 2.2, 2.4, 7.2, 7.0)
    if "DO-214AA" in key or "SMB" in key:
        return make_two_pin_smd(4.2, 2.0, 2.4, 6.4, 4.0)
    if "DO-214AC" in key or "SMA" in key:
        return make_two_pin_smd(4.0, 1.8, 1.7, 6.0, 3.0)
    if "SOD-123" in key:
        return make_two_pin_smd(2.8, 1.1, 1.1, 4.0, 2.0)
    if "VARISTOR" in key:
        return FootprintGeom(
            courtyard_w=7.6,
            courtyard_h=4.6,
            pads=[
                PcbPad("1", -2.5, 0.0, 2.0, 2.0, shape="circle", drill=1.0),
                PcbPad("2", 2.5, 0.0, 2.0, 2.0, shape="circle", drill=1.0),
            ],
        )
    if "FUSE_RADIAL" in key:
        return FootprintGeom(
            courtyard_w=7.8,
            courtyard_h=4.0,
            pads=[
                PcbPad("1", -2.55, 0.0, 2.0, 2.0, shape="circle", drill=1.0),
                PcbPad("2", 2.55, 0.0, 2.0, 2.0, shape="circle", drill=1.0),
            ],
        )
    if "1210" in key:
        return make_two_pin_smd(2.8, 1.1, 2.5, 4.0, 3.0)
    if "0805" in key:
        return make_two_pin_smd(2.0, 1.0, 1.3, 3.0, 1.7)
    if "0402" in key:
        return make_two_pin_smd(1.0, 0.55, 0.6, 1.6, 0.9)
    if "HEADER_1X2" in key or "JMP" in key:
        return make_header_1xn(2)
    if "HEADER_1X4" in key:
        return make_header_1xn(4)
    return make_two_pin_smd(1.6, 0.85, 0.95, 2.6, 1.4)
