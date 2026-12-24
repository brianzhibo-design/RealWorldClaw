#!/usr/bin/env python3
"""Deterministic A4 (210 x 297 mm) ArUco Calibration Mat SVG Generator (pure stdlib).

Generates `a4_calibration_mat.svg` matching the RealWorldClaw `software/organ-loop`
A4 measurement contract:
  - ISO A4 Portrait: exact `210.0 x 297.0 mm` (`1 SVG unit = 1.0 mm`, print at 100% scale)
  - 4 canonical OpenCV `DICT_4X4_50` corner markers (IDs 0, 1, 2, 3), each `50.0 x 50.0 mm`
    with >= 10.0 mm pure-white quiet zones around every marker
  - Exact `100.0 mm` horizontal physical ruler check bar + `50.0 mm` vertical anisotropy check bar
  - Light central placement zone with `Ø66.0 mm` reference ring (330 mL beverage can)

Usage:
    python3 -B hardware/organ-compiler/calibration/generate_mat.py [--out a4_calibration_mat.svg] [--check]
"""

from __future__ import annotations

import argparse
import hashlib
from pathlib import Path

A4_WIDTH_MM = 210.0
A4_HEIGHT_MM = 297.0
MARKER_SIZE_MM = 50.0
RULER_BAR_MM = 100.0
VERTICAL_BAR_MM = 50.0

# Canonical OpenCV 4.x `DICT_4X4_1000_BYTES` (rotation 0) for IDs 0..3
# Source: opencv/modules/objdetect/src/aruco/predefined_dictionaries.hpp (Apache-2.0)
# Unpacked MSB-first into a 4x4 grid where 1 = white cell, 0 = black cell,
# surrounded by a 1-cell solid black border (total 6x6 cells inside 50.0 x 50.0 mm).
DICT_4X4_50_BYTES: dict[int, tuple[int, int]] = {
    0: (181, 50),
    1: (15, 154),
    2: (51, 45),
    3: (153, 70),
}

# Marker top-left corners (mm) giving 15.0 mm safe printer margins and 130.0 x 217.0 mm center span
MARKER_LAYOUT: tuple[tuple[int, float, float, str], ...] = (
    (0, 15.0, 15.0, "TL"),
    (1, 145.0, 15.0, "TR"),
    (2, 145.0, 232.0, "BR"),
    (3, 15.0, 232.0, "BL"),
)


def decode_aruco_4x4(marker_id: int) -> list[list[int]]:
    """Decode canonical 2-byte OpenCV DICT_4X4_50 entry into 4x4 matrix (1=white, 0=black)."""
    b0, b1 = DICT_4X4_50_BYTES[marker_id]
    bits = [(b0 >> (7 - i)) & 1 for i in range(8)] + [(b1 >> (7 - i)) & 1 for i in range(8)]
    return [bits[r * 4 : (r + 1) * 4] for r in range(4)]


def _marker_svg(marker_id: int, x0: float, y0: float, corner: str) -> list[str]:
    grid = decode_aruco_4x4(marker_id)
    cell = MARKER_SIZE_MM / 6.0
    lines = [
        f'  <g id="aruco-id-{marker_id}" data-aruco-dict="DICT_4X4_50" '
        f'data-aruco-id="{marker_id}" data-corner="{corner}" '
        f'data-x-mm="{x0:.2f}" data-y-mm="{y0:.2f}" data-size-mm="{MARKER_SIZE_MM:.2f}" '
        'shape-rendering="crispEdges">',
        f'    <rect x="{x0:.2f}" y="{y0:.2f}" width="{MARKER_SIZE_MM:.2f}" '
        f'height="{MARKER_SIZE_MM:.2f}" fill="#000000"/>',
    ]
    for r in range(4):
        for c in range(4):
            if grid[r][c] == 1:
                cx = x0 + (c + 1) * cell
                cy = y0 + (r + 1) * cell
                lines.append(
                    f'    <rect x="{cx:.4f}" y="{cy:.4f}" width="{cell:.4f}" '
                    f'height="{cell:.4f}" fill="#ffffff"/>'
                )
    # Subtle micro-label placed cleanly inside outer margin without touching dashed border
    lbl_y = y0 - 2.6 if y0 < 100.0 else y0 + MARKER_SIZE_MM + 4.8
    lines.append(
        f'    <text x="{x0 + MARKER_SIZE_MM / 2.0:.2f}" y="{lbl_y:.2f}" '
        f'text-anchor="middle" font-family="Helvetica, Arial, sans-serif" '
        f'font-size="3.1" fill="#4a5568" shape-rendering="auto">DICT_4X4_50 ID:{marker_id} ({corner}) 50.0 mm</text>'
    )
    lines.append("  </g>")
    return lines


def build_a4_calibration_mat_svg() -> str:
    """Build deterministic A4 (210 x 297 mm) SVG string."""
    lines: list[str] = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<svg xmlns="http://www.w3.org/2000/svg" '
        f'width="{A4_WIDTH_MM:.0f}mm" height="{A4_HEIGHT_MM:.0f}mm" '
        f'viewBox="0 0 {A4_WIDTH_MM:.0f} {A4_HEIGHT_MM:.0f}" '
        'data-schema="rwc.a4_calibration_mat.v1" '
        'data-aruco-dict="DICT_4X4_50" '
        f'data-fiducial-mm="{MARKER_SIZE_MM:.1f}" '
        f'data-ruler-bar-mm="{RULER_BAR_MM:.1f}">',
        "  <title>RealWorldClaw A4 Calibration Mat (210 x 297 mm, DICT_4X4_50)</title>",
        '  <rect x="0" y="0" width="210" height="297" fill="#ffffff"/>',
        "",
        "  <!-- Outer safe-margin border (7 mm inset) -->",
        '  <rect x="7" y="7" width="196" height="283" fill="none" '
        'stroke="#cbd5e0" stroke-width="0.3" stroke-dasharray="2 2"/>',
        "",
        "  <!-- Header block between top markers (strictly >= 10 mm quiet zone from markers) -->",
        '  <g id="mat-header" font-family="Helvetica, Arial, sans-serif" text-anchor="middle">',
        '    <text x="105" y="25" font-size="6.0" font-weight="bold" fill="#1a202c">RealWorldClaw</text>',
        '    <text x="105" y="32" font-size="4.3" font-weight="bold" fill="#2d3748">A4 Calibration Mat</text>',
        '    <text x="105" y="39" font-size="3.1" fill="#4a5568">ISO A4: 210 x 297 mm</text>',
        '    <text x="105" y="44.5" font-size="3.1" fill="#4a5568">4x ArUco DICT_4X4_50 (50.0 mm)</text>',
        '    <text x="105" y="51.5" font-size="3.3" font-weight="bold" fill="#c53030">PRINT AT 100% SCALE</text>',
        '    <text x="105" y="56.5" font-size="2.8" fill="#c53030">Disable "Fit to Page" / Verify 100 mm bar</text>',
        "  </g>",
        "",
        "  <!-- Central object placement zone (10 mm reference grid, Y=76..202 -> >=11 mm quiet zone) -->",
        '  <g id="placement-zone">',
        '    <rect x="20" y="76" width="160" height="126" fill="none" stroke="#a0aec0" stroke-width="0.35"/>',
    ]

    # Subtle 10 mm grid inside x=20..180, y=76..202
    for gx in range(30, 180, 10):
        lines.append(
            f'    <line x1="{gx}" y1="76" x2="{gx}" y2="202" stroke="#edf2f7" stroke-width="0.25"/>'
        )
    for gy in range(86, 202, 10):
        lines.append(
            f'    <line x1="20" y1="{gy}" x2="180" y2="{gy}" stroke="#edf2f7" stroke-width="0.25"/>'
        )

    # Center crosshair + reference diameter rings (centered at 100, 139)
    cx, cy = 100.0, 139.0
    lines.extend(
        [
            f'    <line x1="{cx - 45:.1f}" y1="{cy:.1f}" x2="{cx + 45:.1f}" y2="{cy:.1f}" '
            'stroke="#a0aec0" stroke-width="0.3" stroke-dasharray="2 2"/>',
            f'    <line x1="{cx:.1f}" y1="{cy - 45:.1f}" x2="{cx:.1f}" y2="{cy + 45:.1f}" '
            'stroke="#a0aec0" stroke-width="0.3" stroke-dasharray="2 2"/>',
            f'    <circle cx="{cx:.1f}" cy="{cy:.1f}" r="20.0" fill="none" '
            'stroke="#cbd5e0" stroke-width="0.35" stroke-dasharray="1.5 1.5"/>',
            f'    <circle cx="{cx:.1f}" cy="{cy:.1f}" r="33.0" fill="none" '
            'stroke="#718096" stroke-width="0.45" stroke-dasharray="2.5 1.5"/>',
            f'    <circle cx="{cx:.1f}" cy="{cy:.1f}" r="50.0" fill="none" '
            'stroke="#cbd5e0" stroke-width="0.35" stroke-dasharray="1.5 1.5"/>',
            f'    <text x="{cx:.1f}" y="{cy - 35.8:.1f}" text-anchor="middle" '
            'font-family="Helvetica, Arial, sans-serif" font-size="2.9" fill="#4a5568">'
            "Reference Ring: Phi 66.0 mm (330 mL Beverage Can)</text>",
            f'    <text x="{cx:.1f}" y="{cy + 55.0:.1f}" text-anchor="middle" '
            'font-family="Helvetica, Arial, sans-serif" font-size="3.2" fill="#4a5568">'
            "Place target object inside box; photograph from directly overhead (all 4 markers visible)</text>",
            "  </g>",
            "",
            "  <!-- Exact 100.0 mm Horizontal Physical Ruler Verification Bar (Y=210..219 -> 13 mm above bottom markers) -->",
            f'  <g id="ruler-check-bar-100mm" data-length-mm="{RULER_BAR_MM:.1f}" '
            'font-family="Helvetica, Arial, sans-serif">',
            '    <rect x="55.0" y="210.0" width="100.0" height="3.0" fill="#000000"/>',
        ]
    )
    for mm in range(0, 101, 5):
        tx = 55.0 + mm
        tick_h = 3.6 if (mm % 10 == 0) else 2.0
        lines.append(
            f'    <line x1="{tx:.1f}" y1="213.0" x2="{tx:.1f}" y2="{213.0 + tick_h:.1f}" '
            'stroke="#000000" stroke-width="0.35"/>'
        )
        if mm in (0, 25, 50, 75, 100):
            lines.append(
                f'    <text x="{tx:.1f}" y="220.2" text-anchor="middle" font-size="2.8" fill="#1a202c">{mm}</text>'
            )
    lines.extend(
        [
            '    <text x="105.0" y="208.3" text-anchor="middle" font-size="3.2" font-weight="bold" fill="#1a202c">'
            "RULER CHECK BAR: EXACT 100.0 mm (MUST MEASURE 99.0 - 101.0 mm)</text>",
            "  </g>",
            "",
            "  <!-- Exact 50.0 mm Vertical Anisotropy Check Bar (X=188.5, Y=114..164) -->",
            f'  <g id="ruler-check-bar-50mm-y" data-length-mm="{VERTICAL_BAR_MM:.1f}" '
            'font-family="Helvetica, Arial, sans-serif">',
            '    <rect x="188.5" y="114.0" width="2.5" height="50.0" fill="#000000"/>',
            '    <line x1="186.5" y1="114.0" x2="191.0" y2="114.0" stroke="#000000" stroke-width="0.35"/>',
            '    <line x1="186.5" y1="139.0" x2="191.0" y2="139.0" stroke="#000000" stroke-width="0.35"/>',
            '    <line x1="186.5" y1="164.0" x2="191.0" y2="164.0" stroke="#000000" stroke-width="0.35"/>',
            '    <text x="195.2" y="139.0" text-anchor="middle" font-size="2.9" fill="#1a202c" '
            'transform="rotate(90 195.2 139.0)">Y-CHECK: 50.0 mm</text>',
            "  </g>",
            "",
            "  <!-- Bottom footer between bottom markers -->",
            '  <g id="mat-footer" font-family="Helvetica, Arial, sans-serif" text-anchor="middle">',
            '    <text x="105" y="246" font-size="3.1" font-weight="bold" fill="#2d3748">Homography Center Span</text>',
            '    <text x="105" y="252" font-size="3.0" fill="#4a5568">X: 130.0 mm (ID0-ID1 / ID3-ID2)</text>',
            '    <text x="105" y="257" font-size="3.0" fill="#4a5568">Y: 217.0 mm (ID0-ID3 / ID1-ID2)</text>',
            '    <text x="105" y="266" font-size="2.8" fill="#718096">hardware/organ-compiler/calibration</text>',
            '    <text x="105" y="271" font-size="2.8" fill="#718096">rwc.a4_calibration_mat.v1</text>',
            "  </g>",
            "",
            "  <!-- 4 Corner OpenCV DICT_4X4_50 Fiducial Markers (50.0 x 50.0 mm each) -->",
        ]
    )

    for mid, mx, my, corner in MARKER_LAYOUT:
        lines.extend(_marker_svg(mid, mx, my, corner))

    lines.append("</svg>")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    default_out = Path(__file__).resolve().parent / "a4_calibration_mat.svg"
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=default_out, help="Output SVG file path")
    parser.add_argument(
        "--check",
        action="store_true",
        help="Verify existing SVG matches deterministic generation byte-for-byte",
    )
    args = parser.parse_args(argv)

    svg_bytes = build_a4_calibration_mat_svg().encode("utf-8")
    if args.check:
        if not args.out.is_file() or args.out.read_bytes() != svg_bytes:
            print(f"MISMATCH: {args.out}")
            return 1
        print(f"OK deterministic match: {args.out.name} ({len(svg_bytes)} B)")
        return 0

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_bytes(svg_bytes)
    sha = hashlib.sha256(svg_bytes).hexdigest()
    print(f"Wrote {args.out.name} ({len(svg_bytes)} B, sha256={sha[:12]})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
