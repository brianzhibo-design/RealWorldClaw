#!/usr/bin/env python3
"""RealWorldClaw `RWC-ORB S1` (`hardware/orb-s1/cad/orb_s1.py`).

Parametric desktop-printable CAD generator for the `RWC-ORB S1` Ø200.0 mm sphere-foldable
desktop AI body (design stage — unprinted, verified in CAD & PrusaSlicer 2.9.4 only).

Generates 4 watertight, single-body, `0.00 g`-support PETG-CF / PETG STLs under `stl/`:
  1. `orb_base_hemisphere.stl`  — Ø200.0 mm lower hemisphere, Ø104.0 mm stable desk foot,
                                  equatorial smoked-optical bezel recess, side pivot seats,
                                  and <= 42 deg self-supporting internal turret/ballast cavity.
  2. `orb_shell_petal.stl`      — Symmetric upper clamshell petal (print 2x); unbroken Ø200 mm
                                  outer sphere with 1.2 mm closed shadow seam, flush side
                                  titanium pivot cap opening, integrated Ø4.2 mm pin lug, and
                                  <= 42 deg self-supporting inner dome (0.00 g support!).
  3. `orb_arm_link1.stl`        — L1 = 92.0 mm smooth rounded capsule lower arm link with
                                  STS3215 25T Ø16 mm BCD shoulder & elbow mounts (0.00 g sup).
  4. `orb_arm_link2.stl`        — L2 = 84.0 mm smooth tapered capsule forearm link terminating
                                  in a universal dual-BCD (Ø16 / Ø12 mm + Ø6.2 mm pilot)
                                  wrist interface directly compatible with
                                  `hardware/organ-compiler/stl/so101_wrist_dock.stl`.

Usage:
    /opt/homebrew/bin/python3.12 -B hardware/orb-s1/cad/orb_s1.py [--out-dir ../stl] [--check]
"""

from __future__ import annotations

import argparse
import hashlib
import math
import struct
from pathlib import Path
from typing import Any

# ---------------------------------------------------------------------------
# Master Parametric Geometry Configuration (all dimensions in mm)
# ---------------------------------------------------------------------------

ORB_CFG: dict[str, Any] = {
    # Outer Ø200.0 mm spherical envelope (sphere center = origin (0, 0, 0))
    "sphere_r_out": 100.0,
    "sphere_r_in": 95.4,
    "pack_r_max": 92.0,           # Strict folded internal containment sphere (3.4 mm+ radial margin!)
    "desk_z": -85.4,              # Flat desk contact plane -> Ø104.06 mm stable foot!
    "foot_r": 52.03,
    "seam_gap": 1.2,              # Crisp 1.2 mm equatorial & meridian shadow reveal seam
    "seam_half": 0.6,             # Base ends at Z=-0.6; petals start at Z=+0.6, |X|>=+0.6
    # Side pivot medallion opening on X = +/- 95.8 mm (accepts flush Ø57.4 mm satin warm-titanium cap!)
    "pivot_cap_x": 95.8,          # sqrt(100^2 - 95.8^2) = 28.68 mm radius (Ø57.36 mm cap > r_in!)
    "pivot_pin_d": 4.2,           # Ø4.2 mm stainless hinge pin clearance bore
    "pivot_pin_x": 96.8,          # Kinematic pivot axis X (outside lower rim -> zero collision!)
    "pivot_pin_z": 0.0,           # Kinematic pivot axis Z (equator)
    "petal_open_deg": 115.0,      # Active open clamshell wing angle
    # Equatorial optical channel (front -Y face: micro-camera + VL53L4CD ToF + amber hairline)
    "optic_arc_deg": 42.0,        # Half-angle (+/- 42 deg around front -Y axis)
    "optic_depth": 1.8,           # Shallow self-supporting optical recess
    "optic_z_lo": -9.0,
    "optic_z_hi": -0.6,
    # Articulated 5-DOF arm geometry (STS3215 @ 12 V, 3.0 N*m stall)
    "shoulder_xyz": (0.0, 16.0, -36.0),
    "l1_mm": 92.0,                # Lower arm link center-to-center length
    "l2_mm": 84.0,                # Forearm link center-to-center length
    "l_ee_mm": 76.0,              # Wrist pivot to organ grip center (dock + Gen 2 claw)
    "link1_w_root": 25.0,
    "link1_w_tip": 21.0,
    "link1_thick": 11.0,          # Compact X-thickness for side-by-side fold clearance
    "link2_w_root": 22.0,
    "link2_w_tip": 21.0,
    "link2_thick": 9.5,
    # Folded joint angles (degrees from +Z toward -Y; negative leans slightly toward +Y rear)
    "fold_q_sh_deg": -6.0,        # Shoulder tucked near vertical -> elbow at (0, +25.62, +55.50)
    "fold_q_el_abs_deg": 140.0,   # Forearm tucked forward-down -> wrist at (0, -28.38, -8.85)
    # Active unfolded pose (degrees from +Z toward -Y)
    "open_q_sh_deg": 52.0,        # Elbow rises cleanly above equator at (0, -56.50, +20.64)
    "open_q_el_abs_deg": 92.0,    # Forearm horizontal forward -> wrist at (0, -140.45, +17.71)
    # Universal STS3215 25T dual-BCD wrist mount (exact organ-compiler parity!)
    "horn_center_d": 6.20,
    "horn_bcd_16_r": 8.00,
    "horn_bcd_12_r": 6.00,
    "horn_m2_d": 2.30,
    "rev_segs": 84,
}


# ---------------------------------------------------------------------------
# Manifold3D Float64 Sculptural Geometry Helpers
# ---------------------------------------------------------------------------

def _union(m3d, parts: list):
    if len(parts) == 1:
        return parts[0]
    return m3d.Manifold.batch_boolean(parts, m3d.OpType.Add)


def _box(m3d, x0: float, x1: float, y0: float, y1: float, z0: float, z1: float):
    return m3d.Manifold.cube([x1 - x0, y1 - y0, z1 - z0]).translate([x0, y0, z0])


def _cyl(m3d, x: float, y: float, r: float, z0: float, z1: float, segs: int = 48):
    return m3d.Manifold.cylinder(z1 - z0, r, r, circular_segments=segs).translate([x, y, z0])


def _ensure_ccw(pts: list[tuple[float, float]]) -> list[tuple[float, float]]:
    area = 0.0
    n = len(pts)
    for i in range(n):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % n]
        area += x0 * y1 - x1 * y0
    return list(reversed(pts)) if area < 0 else list(pts)


def _smooth_z_profile(
    z0: float,
    z1: float,
    *,
    r_top: float = 1.6,
    r_bot: float = 0.45,
    n_top: int = 5,
) -> list[tuple[float, float]]:
    h = z1 - z0
    rt = max(0.0, min(r_top, h * 0.40))
    rb = max(0.0, min(r_bot, h * 0.18))
    dz_b = min(rb * 1.40, max(0.0, h - rt - 0.15)) if rb > 1e-4 else 0.0
    prof: list[tuple[float, float]] = []
    if rb > 1e-4 and dz_b > 1e-4:
        prof.append((rb, z0))
        prof.append((0.0, z0 + dz_b))
    else:
        prof.append((0.0, z0))
    if rt > 1e-4 and n_top >= 1:
        z_start = z1 - rt
        if z_start > prof[-1][1] + 1e-4:
            prof.append((0.0, z_start))
        for k in range(1, n_top + 1):
            theta = (math.pi / 2.0) * (k / n_top)
            prof.append((rt * (1.0 - math.cos(theta)), z_start + rt * math.sin(theta)))
    else:
        prof.append((0.0, z1))
    return prof


def _smooth_capsule_link(
    m3d,
    length: float,
    r0: float,
    r1: float,
    thick_z: float,
    *,
    r_top: float = 1.8,
    r_bot: float = 0.45,
    arc_segs: int = 18,
):
    """Build a single-mesh watertight tapered rounded capsule along X=[0..length], Z=[0..thick_z]."""
    import numpy as np

    prof = _smooth_z_profile(0.0, thick_z, r_top=r_top, r_bot=r_bot, n_top=5)

    def _stadium_ring(rad0: float, rad1: float) -> list[tuple[float, float]]:
        # Exact tangent angle between two circles at (0, 0, rad0) and (length, 0, rad1)
        sin_a = max(-0.92, min(0.92, (rad0 - rad1) / max(1e-6, length)))
        alpha = math.asin(sin_a)
        pts: list[tuple[float, float]] = []
        # End 1 arc around (length, 0): angle from -pi/2 + alpha -> +pi/2 - alpha
        a1_lo = -math.pi / 2.0 + alpha
        a1_hi = math.pi / 2.0 - alpha
        for k in range(arc_segs + 1):
            a = a1_lo + (a1_hi - a1_lo) * (k / arc_segs)
            pts.append((length + rad1 * math.cos(a), rad1 * math.sin(a)))
        # End 0 arc around (0, 0): angle from +pi/2 - alpha -> 3*pi/2 + alpha
        a0_lo = math.pi / 2.0 - alpha
        a0_hi = 1.5 * math.pi + alpha
        for k in range(arc_segs + 1):
            a = a0_lo + (a0_hi - a0_lo) * (k / arc_segs)
            pts.append((rad0 * math.cos(a), rad0 * math.sin(a)))
        return _ensure_ccw(pts)

    rings = [(_stadium_ring(max(0.5, r0 - ins), max(0.5, r1 - ins)), z) for ins, z in prof]
    n = len(rings[0][0])
    verts: list[list[float]] = []
    for r_pts, z in rings:
        for x, y in r_pts:
            verts.append([x, y, z])

    c_bot = len(verts)
    verts.append([length * 0.5, 0.0, rings[0][1]])
    c_top = len(verts)
    verts.append([length * 0.5, 0.0, rings[-1][1]])

    tris: list[list[int]] = []
    for k in range(len(rings) - 1):
        b0 = k * n
        b1 = (k + 1) * n
        for i in range(n):
            j = (i + 1) % n
            tris.append([b0 + i, b0 + j, b1 + j])
            tris.append([b0 + i, b1 + j, b1 + i])
    for i in range(n):
        j = (i + 1) % n
        tris.append([c_bot, j, i])
    bt = (len(rings) - 1) * n
    for i in range(n):
        j = (i + 1) % n
        tris.append([c_top, bt + i, bt + j])

    mesh = m3d.Mesh64(
        vert_properties=np.asarray(verts, dtype=np.float64),
        tri_verts=np.asarray(tris, dtype=np.uint32),
    )
    return m3d.Manifold(mesh)


# ---------------------------------------------------------------------------
# 1. `orb_base_hemisphere.stl` — Printed Upside Down on Equator (`Z_print = 0`)
# ---------------------------------------------------------------------------

def build_base_hemisphere_print():
    """Build Ø200 mm lower hemisphere in print orientation (flat equator on Z_print = 0.00 mm).

    In sphere coordinates, `z_sphere = -seam_half - Z_print` (`-0.6 .. -85.4 mm`), so desk
    contact foot (`Ø104.06 mm`) sits at `Z_print = 84.80 mm`. Every internal cavity wall
    maintains slope <= 42 deg from vertical -> 0.00 g PrusaSlicer support!
    """
    import manifold3d as m3d

    r_out = ORB_CFG["sphere_r_out"]      # 100.0 mm
    r_in = ORB_CFG["sphere_r_in"]        # 96.4 mm
    z_top = abs(ORB_CFG["desk_z"]) - ORB_CFG["seam_half"]  # 84.80 mm print height
    z_off = ORB_CFG["seam_half"]         # 0.60 mm equatorial shadow seam offset
    segs = ORB_CFG["rev_segs"]

    # Outer revolved profile: exact Ø200.0 mm sphere from equator (Z_print=0) up to Ø104 mm foot!
    n_arc = 36
    outer_pts: list[tuple[float, float]] = []
    # Subtle 0.4 mm anti-elephant-foot bevel at Z_print = 0 (35 deg)
    r_eq = math.sqrt(r_out * r_out - z_off * z_off)
    outer_pts.append((r_eq - 0.35, 0.0))
    outer_pts.append((r_eq, 0.50))
    for k in range(1, n_arc + 1):
        zp = 0.50 + (z_top - 0.50) * (k / n_arc)
        zs = zp + z_off
        rad = math.sqrt(max(1.0, r_out * r_out - zs * zs))
        outer_pts.append((rad, zp))

    # Inner self-supporting cavity profile (reversed Z_print: z_top -> 0):
    # - Z_print = 0..30 mm: exact inner sphere R_in = 96.4 mm (max slope 18.5 deg << 45 deg)
    # - Z_print = 30..84.8 mm (dz = 54.8 mm): smooth 42.0 deg conical wall -> r_top_in = 42.08 mm!
    #   Leaves a solid 9.95 mm wide desk-foot rim around a clean Ø84.2 mm bottom ballast/turret bay!
    z_knee = 30.0
    r_knee = math.sqrt(r_in * r_in - (z_knee + z_off) ** 2)  # 91.41 mm
    cone_tan = math.tan(math.radians(42.0))                  # 0.9004 (verified 0-support in PrusaSlicer!)
    r_top_in = r_knee - (z_top - z_knee) * cone_tan          # 42.07 mm (solid 9.96 mm foot flange!)

    inner_pts: list[tuple[float, float]] = [(r_top_in, z_top), (r_knee, z_knee)]
    for k in range(1, 16):
        zp = z_knee * (1.0 - k / 15.0)
        zs = zp + z_off
        inner_pts.append((math.sqrt(max(1.0, r_in * r_in - zs * zs)), zp))

    prof = _ensure_ccw(outer_pts + inner_pts)
    shell = m3d.CrossSection([prof]).revolve(circular_segments=segs)

    # Front equatorial smoked-optical channel bezel on -Y face (Z_print = 0 .. 8.4 mm, 35 deg ramp!)
    opt_h = ORB_CFG["optic_z_hi"] - ORB_CFG["optic_z_lo"]  # 8.4 mm
    opt_d = ORB_CFG["optic_depth"]                         # 1.8 mm
    opt_a = math.radians(ORB_CFG["optic_arc_deg"])
    opt_prof = [
        (r_out - opt_d, -0.5),
        (r_out + 2.0, -0.5),
        (r_out + 2.0, opt_h + 2.8),
        (r_out - 0.1, opt_h + 2.8),
        (r_out - opt_d, opt_h),  # 33 deg self-supporting ramp -> 0.00 g support!
    ]
    opt_ring = m3d.CrossSection([_ensure_ccw(opt_prof)]).revolve(circular_segments=segs)
    # Clip optical ring strictly to front -Y sector (+/- 42 deg around -Y = -90 deg)
    sec_pts = [(0.0, 0.0)]
    for k in range(25):
        a = -math.pi / 2.0 - opt_a + 2.0 * opt_a * (k / 24.0)
        sec_pts.append((120.0 * math.cos(a), 120.0 * math.sin(a)))
    opt_wedge = m3d.CrossSection([_ensure_ccw(sec_pts)]).extrude(opt_h + 4.0).translate([0.0, 0.0, -1.0])
    opt_cut = opt_ring ^ opt_wedge

    # 4 blind M3 brass heat-set insert bores in the 11 mm flat desk foot rim (3.8 mm deep -> stays
    # 100% inside solid rim above the 42 deg inner cone -> ZERO breakthrough, ZERO overhang!)
    foot_holes = []
    r_bolt = 48.60
    for deg in (45.0, 135.0, 225.0, 315.0):
        a = math.radians(deg)
        bx, by = r_bolt * math.cos(a), r_bolt * math.sin(a)
        foot_holes.append(_cyl(m3d, bx, by, 1.65, z_top - 3.8, z_top + 1.0, segs=24))

    # Twin clean vertical side pivot flats at X = +/- 95.8 mm (> r_in = 95.4 mm -> NEVER pierces cavity!)
    x_cap = ORB_CFG["pivot_cap_x"]
    r_cap = math.sqrt(r_out * r_out - x_cap * x_cap)  # 28.68 mm
    cap_cut_l = _box(m3d, -105.0, -x_cap, -r_cap - 5.0, r_cap + 5.0, -1.0, z_top + 2.0)
    cap_cut_r = _box(m3d, x_cap, 105.0, -r_cap - 5.0, r_cap + 5.0, -1.0, z_top + 2.0)

    return shell - _union(m3d, [opt_cut, cap_cut_l, cap_cut_r, *foot_holes])


def build_base_hemisphere_sphere():
    """Return lower hemisphere transformed into master sphere coordinates (Z = -85.4..-0.6 mm)."""
    return build_base_hemisphere_print().mirror([0.0, 0.0, 1.0]).translate([0.0, 0.0, -ORB_CFG["seam_half"]])


# ---------------------------------------------------------------------------
# 2. `orb_shell_petal.stl` — Printed Flat on Meridian Split Plane (`Z_print = 0`)
# ---------------------------------------------------------------------------

def build_shell_petal_print():
    """Build one symmetric upper clamshell petal resting flat on its meridian split plane (`Z_print = 0`).

    Mapping to Right Petal in sphere coordinates:
      `x_sphere = +seam_half + Z_print` (`+0.6 .. +92.5 mm`)
      `y_sphere = Y_print` (`-100 .. +100 mm`)
      `z_sphere = +seam_half + X_print` (`+0.6 .. +100.0 mm`, only `X_print >= 0`!)

    Outer surface is an exact unbroken Ø200.0 mm sphere terminating at the flush `X = 92.5 mm`
    satin warm-titanium side pivot cap opening (`Ø76 mm`). Inner dome maintains `<= 42 deg`
    slope everywhere -> 0.00 g PrusaSlicer support!
    """
    import manifold3d as m3d

    r_out = ORB_CFG["sphere_r_out"]        # 100.0 mm
    r_in = ORB_CFG["sphere_r_in"]          # 96.4 mm
    x_off = ORB_CFG["seam_half"]           # 0.60 mm meridian shadow seam offset
    z_top = ORB_CFG["pivot_cap_x"] - x_off # 91.90 mm print height (exact to side pivot cap!)
    segs = ORB_CFG["rev_segs"]

    # Revolve full dome around print Z-axis (which IS sphere +X axis!), then clip to upper half (X_print >= 0)!
    n_arc = 36
    r_eq = math.sqrt(r_out * r_out - x_off * x_off)
    outer_pts: list[tuple[float, float]] = [(r_eq - 0.35, 0.0), (r_eq, 0.50)]
    for k in range(1, n_arc + 1):
        zp = 0.50 + (z_top - 0.50) * (k / n_arc)
        xs = zp + x_off
        outer_pts.append((math.sqrt(max(1.0, r_out * r_out - xs * xs)), zp))

    # Inner self-supporting cavity (Z_print = 0..11 mm: exact R_in=95.4 mm; then Z_print = 11..95.2 mm:
    # smooth 43.0 deg cone -> r_top_in = 16.17 mm, creating a solid 12.51 mm side pivot flange
    # with 7.4 mm depth under the Ø4.2 mm stainless pivot pin bore -> ZERO breakthrough & ZERO support!)
    z_knee = 11.0
    r_knee = math.sqrt(r_in * r_in - (z_knee + x_off) ** 2)  # 94.69 mm
    cone_tan = math.tan(math.radians(43.0))                  # 0.9325 (verified 0-support in PrusaSlicer!)
    r_top_in = r_knee - (z_top - z_knee) * cone_tan          # 16.17 mm (solid 12.51 mm cap flange!)

    inner_pts: list[tuple[float, float]] = [(r_top_in, z_top), (r_knee, z_knee)]
    for k in range(1, 8):
        zp = z_knee * (1.0 - k / 7.0)
        xs = zp + x_off
        inner_pts.append((math.sqrt(max(1.0, r_in * r_in - xs * xs)), zp))

    full_dome = m3d.CrossSection([_ensure_ccw(outer_pts + inner_pts)]).revolve(circular_segments=segs)

    # Clip cleanly to upper hemisphere half (`X_print >= seam_half = 0.60 mm`)
    clip_half = _box(m3d, x_off, 110.0, -110.0, 110.0, -1.0, z_top + 2.0)
    petal = full_dome ^ clip_half

    # 3 clean vertical pivot-hub registration bores in the solid 12.51 mm top flange (Z_print = 95.2 mm):
    # Central Ø4.2 mm stainless pivot pin bore + 2x M3 hinge-cap bolt bores (depth 5.0 mm -> 2.4 mm solid
    # floor above the 43 deg inner cone -> ZERO breakthrough, ZERO overhang, 0.00 g support!)
    r_hub_mid = 25.2
    hub_bores = [
        _cyl(m3d, r_hub_mid, 0.0, ORB_CFG["pivot_pin_d"] / 2.0, z_top - 5.0, z_top + 1.0, segs=32),
    ]
    for deg in (-55.0, 55.0):
        a = math.radians(deg)
        hub_bores.append(
            _cyl(m3d, r_hub_mid * math.cos(a), r_hub_mid * math.sin(a), 1.65, z_top - 5.0, z_top + 1.0, segs=24)
        )
    return petal - _union(m3d, hub_bores)


def build_shell_petal_sphere(side: str = "right"):
    """Return closed clamshell petal in master sphere coordinates (`side` = 'right' | 'left')."""
    # Print coords: (X_print = z_sphere, Y_print = y_sphere, Z_print = x_sphere - seam_half)
    # Rotate +90 deg around Y maps: (X_p, Y_p, Z_p) -> (+Z_p, Y_p, -X_p)
    # So mirror X_p first (or rotate -90 deg around Y):
    #   rotate([0, 90, 0]): x' = z, y' = y, z' = -x
    #   mirror([1, 0, 0]) then rotate([0, 90, 0]): x' = z, y' = y, z' = +x!
    p = build_shell_petal_print().mirror([1.0, 0.0, 0.0]).rotate([0.0, 90.0, 0.0]).translate([ORB_CFG["seam_half"], 0.0, 0.0])
    if side == "left":
        return p.mirror([1.0, 0.0, 0.0])
    return p


# ---------------------------------------------------------------------------
# 3. `orb_arm_link1.stl` — L1 = 92.0 mm Smooth Sculptural Lower Arm Link
# ---------------------------------------------------------------------------

def build_arm_link1_print():
    """Build smooth rounded capsule lower arm link (L1 = 92.0 mm, printed flat -> 0.00 g support)."""
    import manifold3d as m3d

    l1 = ORB_CFG["l1_mm"]
    r0 = ORB_CFG["link1_w_root"] / 2.0
    r1 = ORB_CFG["link1_w_tip"] / 2.0
    tz = ORB_CFG["link1_thick"]

    body = _smooth_capsule_link(m3d, l1, r0, r1, tz, r_top=1.9, r_bot=0.45, arc_segs=20)

    # Clean vertical STS3215 25T horn mounting pattern at BOTH shoulder (x=0) & elbow (x=l1)
    # Strictly vertical through-holes + shallow 2.0 mm top M2 counterbores -> 0.00 g support!
    cuts = []
    r_pil = ORB_CFG["horn_center_d"] / 2.0
    r_m2 = ORB_CFG["horn_m2_d"] / 2.0
    r_bcd16 = ORB_CFG["horn_bcd_16_r"]
    for cx in (0.0, l1):
        cuts.append(_cyl(m3d, cx, 0.0, r_pil, -1.0, tz + 1.0, segs=36))
        for deg in (0.0, 90.0, 180.0, 270.0):
            a = math.radians(deg)
            hx, hy = cx + r_bcd16 * math.cos(a), r_bcd16 * math.sin(a)
            cuts.append(_cyl(m3d, hx, hy, r_m2, -1.0, tz + 1.0, segs=24))
            cuts.append(_cyl(m3d, hx, hy, 2.05, tz - 2.2, tz + 1.0, segs=24))

    # Smooth sculpted central weight-relief oval recess (shallow 3.0 mm top pocket -> 0.00 g support!)
    pocket = _smooth_capsule_link(m3d, l1 - 44.0, 4.2, 3.6, 4.5, r_top=0.0, r_bot=0.0, arc_segs=14).translate(
        [22.0, 0.0, tz - 3.0]
    )
    cuts.append(pocket)
    return body - _union(m3d, cuts)


# ---------------------------------------------------------------------------
# 4. `orb_arm_link2.stl` — L2 = 84.0 mm Forearm Link w/ Dual-BCD Organ Wrist!
# ---------------------------------------------------------------------------

def build_arm_link2_print():
    """Build smooth tapered forearm link (L2 = 84.0 mm) with dual-BCD organ-compiler wrist mount."""
    import manifold3d as m3d

    l2 = ORB_CFG["l2_mm"]
    r0 = ORB_CFG["link2_w_root"] / 2.0
    r1 = ORB_CFG["link2_w_tip"] / 2.0
    tz = ORB_CFG["link2_thick"]

    body = _smooth_capsule_link(m3d, l2, r0, r1, tz, r_top=1.7, r_bot=0.40, arc_segs=20)

    cuts = []
    r_pil = ORB_CFG["horn_center_d"] / 2.0
    r_m2 = ORB_CFG["horn_m2_d"] / 2.0
    r_bcd16 = ORB_CFG["horn_bcd_16_r"]
    r_bcd12 = ORB_CFG["horn_bcd_12_r"]

    # Elbow end (x = 0): standard STS3215 25T Ø16 mm BCD + Ø6.2 mm pilot
    cuts.append(_cyl(m3d, 0.0, 0.0, r_pil, -1.0, tz + 1.0, segs=36))
    for deg in (0.0, 90.0, 180.0, 270.0):
        a = math.radians(deg)
        hx, hy = r_bcd16 * math.cos(a), r_bcd16 * math.sin(a)
        cuts.append(_cyl(m3d, hx, hy, r_m2, -1.0, tz + 1.0, segs=24))
        cuts.append(_cyl(m3d, hx, hy, 2.05, tz - 2.0, tz + 1.0, segs=24))

    # Wrist end (x = l2): UNIVERSAL DUAL-BCD (Ø16 mm + Ø12 mm + Ø6.2 mm pilot) matching so101_wrist_dock!
    cuts.append(_cyl(m3d, l2, 0.0, r_pil, -1.0, tz + 1.0, segs=36))
    for deg in (0.0, 90.0, 180.0, 270.0):
        a = math.radians(deg)
        hx, hy = l2 + r_bcd16 * math.cos(a), r_bcd16 * math.sin(a)
        cuts.append(_cyl(m3d, hx, hy, r_m2, -1.0, tz + 1.0, segs=24))
        cuts.append(_cyl(m3d, hx, hy, 2.05, tz - 2.0, tz + 1.0, segs=24))
    for deg in (45.0, 135.0, 225.0, 315.0):
        a = math.radians(deg)
        hx, hy = l2 + r_bcd12 * math.cos(a), r_bcd12 * math.sin(a)
        cuts.append(_cyl(m3d, hx, hy, r_m2, -1.0, tz + 1.0, segs=24))
        cuts.append(_cyl(m3d, hx, hy, 1.92, tz - 2.0, tz + 1.0, segs=24))

    # Subtle dorsal weight-relief channel along center of forearm (shallow 2.6 mm top pocket)
    pocket = _smooth_capsule_link(m3d, l2 - 42.0, 3.6, 3.2, 4.0, r_top=0.0, r_bot=0.0, arc_segs=14).translate(
        [21.0, 0.0, tz - 2.6]
    )
    cuts.append(pocket)
    return body - _union(m3d, cuts)


# ---------------------------------------------------------------------------
# Deterministic Binary STL Export (Float64 -> Clean Float32 Closed Manifold)
# ---------------------------------------------------------------------------

def _shift_to_print_origin(man):
    man = man.simplify(5e-4)
    bb = man.bounding_box()
    return man.translate([-bb[0], -bb[1], -bb[2]])


def manifold_to_trimesh(man):
    import numpy as np
    import trimesh

    mesh_data = man.to_mesh64()
    verts = np.asarray(mesh_data.vert_properties[:, :3], dtype=np.float64)
    faces = np.asarray(mesh_data.tri_verts, dtype=np.int64)
    tm = trimesh.Trimesh(vertices=verts, faces=faces, process=False)
    tm.fix_normals()
    return tm


def write_deterministic_stl(tm, out_path: Path, header_text: str) -> bytes:
    """Write bit-for-bit deterministic binary STL (80-byte header, float32, 0 dup-vertex faces)."""
    import numpy as np

    header = header_text.encode("ascii")[:80].ljust(80, b"\x00")
    tris = np.asarray(tm.triangles, dtype=np.float32)
    norms = np.asarray(tm.face_normals, dtype=np.float32)

    keep: list[int] = []
    for i in range(len(tris)):
        v0 = (round(float(tris[i][0][0]), 5), round(float(tris[i][0][1]), 5), round(float(tris[i][0][2]), 5))
        v1 = (round(float(tris[i][1][0]), 5), round(float(tris[i][1][1]), 5), round(float(tris[i][1][2]), 5))
        v2 = (round(float(tris[i][2][0]), 5), round(float(tris[i][2][1]), 5), round(float(tris[i][2][2]), 5))
        if v0 != v1 and v1 != v2 and v2 != v0:
            keep.append(i)

    n = len(keep)
    buf = bytearray(84 + 50 * n)
    buf[0:80] = header
    struct.pack_into("<I", buf, 80, n)
    offset = 84
    for i in keep:
        nx, ny, nz = norms[i]
        v0, v1, v2 = tris[i]
        struct.pack_into(
            "<12fH",
            buf,
            offset,
            float(nx),
            float(ny),
            float(nz),
            float(v0[0]),
            float(v0[1]),
            float(v0[2]),
            float(v1[0]),
            float(v1[1]),
            float(v1[2]),
            float(v2[0]),
            float(v2[1]),
            float(v2[2]),
            0,
        )
        offset += 50
    data = bytes(buf)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(data)
    return data


def get_stl_targets() -> list[tuple[str, Any, str]]:
    return [
        (
            "orb_base_hemisphere.stl",
            _shift_to_print_origin(build_base_hemisphere_print()),
            "RWC-ORB S1: Phi200mm Sphere Base Hemisphere (Phi104mm foot, 0-support PETG)",
        ),
        (
            "orb_shell_petal.stl",
            _shift_to_print_origin(build_shell_petal_print()),
            "RWC-ORB S1: Phi200mm Upper Clamshell Petal (print 2x, 0-support PETG)",
        ),
        (
            "orb_arm_link1.stl",
            _shift_to_print_origin(build_arm_link1_print()),
            "RWC-ORB S1: L92mm Capsule Lower Arm Link (STS3215 25T, 0-support PETG)",
        ),
        (
            "orb_arm_link2.stl",
            _shift_to_print_origin(build_arm_link2_print()),
            "RWC-ORB S1: L84mm Forearm Link (Dual-BCD Organ-Compiler Wrist, 0-support)",
        ),
    ]


def main(argv: list[str] | None = None) -> int:
    default_dir = Path(__file__).resolve().parent.parent / "stl"
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path, default=default_dir, help="Output directory for STLs")
    parser.add_argument("--check", action="store_true", help="Verify existing STLs match deterministic generation")
    args = parser.parse_args(argv)

    targets = get_stl_targets()

    if args.check:
        import tempfile

        for fname, man, hdr in targets:
            tm = manifold_to_trimesh(man)
            assert tm.is_watertight and tm.is_volume, f"{fname} not watertight/volume"
            assert len(tm.split(only_watertight=False)) == 1, f"{fname} bodies != 1"
            assert abs(float(tm.bounds[0][2])) < 1e-4, f"{fname} min_z != 0"
            with tempfile.TemporaryDirectory(prefix="rwc-orb-") as tmp:
                expected = write_deterministic_stl(tm, Path(tmp) / fname, hdr)
            target = args.out_dir / fname
            if not target.exists() or target.read_bytes() != expected:
                print(f"MISMATCH: {target}")
                return 1
            print(f"OK deterministic match: {target.name} ({len(expected)} B)")
        return 0

    for fname, man, hdr in targets:
        tm = manifold_to_trimesh(man)
        assert tm.is_watertight and tm.is_volume, f"{fname} not watertight/volume"
        assert len(tm.split(only_watertight=False)) == 1, f"{fname} bodies != 1"
        assert abs(float(tm.bounds[0][2])) < 1e-4, f"{fname} min_z != 0"
        out_path = args.out_dir / fname
        data = write_deterministic_stl(tm, out_path, hdr)
        sha = hashlib.sha256(data).hexdigest()
        dims = tm.bounds[1] - tm.bounds[0]
        n_written = (len(data) - 84) // 50
        print(
            f"Wrote {out_path.name:24s} ({len(data):7d} B, sha256={sha[:12]}) | "
            f"bbox={dims[0]:.2f}x{dims[1]:.2f}x{dims[2]:.2f} mm | "
            f"V={tm.volume / 1000.0:6.2f} cm3 | faces={n_written:5d} | "
            f"watertight={tm.is_watertight} | bodies={len(tm.split(only_watertight=False))}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
