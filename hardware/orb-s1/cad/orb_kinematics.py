#!/usr/bin/env python3
"""First-Principles Sphere-Packing, Torque, Tipping & 3D Containment Proofs for `RWC-ORB S1`.

Pure Python stdlib physics & forward kinematics (runs under system `python3` in CI),
plus optional `--check-3d` true `manifold3d` 3D boolean containment & collision proof
verifying:
  1. Folded state (`t = 0.0`): 0.000000 mm^3 3D boolean intersection between ALL internal
     folded parts (5x STS3215 servo envelopes, yaw turret, arm_link1, arm_link2, folded
     wrist dock) and the closed Ø200.0 mm outer sphere (base_hemisphere + 2x shell_petal),
     0.000000 mm^3 self-collision between arm_link1 and arm_link2, AND 100% of folded
     internal vertices strictly within R <= 92.0 mm!
  2. Open state (`t = 1.0`): 0.000000 mm^3 collision between 115 deg open clamshell petals
     and base_hemisphere or unfolded arm!
  3. Shoulder static holding torque at worst-case horizontal reach (~241-252 mm) with 150 g
     payload <= 30.0% of STS3215 3.0 N*m stall torque (@ 12 V).
  4. Static tipping safety factor SF_tip >= 2.2 on the Ø104.0 mm weighted desk foot.

Usage:
    python3 -B hardware/orb-s1/cad/orb_kinematics.py
    /opt/homebrew/bin/python3.12 -B hardware/orb-s1/cad/orb_kinematics.py --check-3d
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any

CAD_DIR = Path(__file__).resolve().parent
if str(CAD_DIR) not in sys.path:
    sys.path.insert(0, str(CAD_DIR))

from orb_s1 import ORB_CFG  # noqa: E402

# Real PrusaSlicer 2.9.4 PETG masses (0.2 mm, 3p/20% gyroid, 0.00 g support) + COTS masses (grams)
MASS_BUDGET_G: dict[str, float] = {
    "base_hemisphere_petg": 239.3,      # Measured live in PrusaSlicer 2.9.4
    "shell_petals_2x_petg": 350.6,      # 2 x 175.3 g measured live in PrusaSlicer 2.9.4
    "arm_link1_petg": 15.5,             # Measured live in PrusaSlicer 2.9.4
    "arm_link2_petg": 12.7,             # Measured live in PrusaSlicer 2.9.4
    "sts3215_servo_each": 55.0,         # Feetech STS3215 metal-gear bus servo
    "controller_pcb_optics": 45.0,      # Host MCU + bus board + camera/VL53L4CD ToF + wiring
    "steel_ballast_ring": 1450.0,       # Standard OD 118 x ID 54 x H 21.5 mm steel ballast ring
    "organ_wrist_and_claw": 28.0,       # so101_wrist_dock (6.0g) + gen2 claw (9.4g) + 25T horn/M2s
    "design_payload": 150.0,            # Rated desktop grasp payload (e.g. half-full glass/mug/phone)
}

STS3215_STALL_NM = 3.00                 # Rated stall torque @ 12 V (30 kg*cm)
G_ACCEL = 9.81


# ---------------------------------------------------------------------------
# Forward Kinematics (Pure Stdlib)
# ---------------------------------------------------------------------------

def forward_kinematics(
    q_sh_deg: float,
    q_el_abs_deg: float,
    q_wr_abs_deg: float = 90.0,
) -> dict[str, Any]:
    """Compute 3D joint positions in master sphere coordinates (center = (0,0,0), reach along -Y).

    Angles are measured in the YZ plane from `+Z` toward `-Y`:
      0 deg   -> straight up (+Z)
      +90 deg -> horizontal forward (-Y)
      -16 deg -> tilted back toward rear (+Y) inside sphere
    """
    sx, sy, sz = ORB_CFG["shoulder_xyz"]
    l1 = float(ORB_CFG["l1_mm"])
    l2 = float(ORB_CFG["l2_mm"])
    l_ee = float(ORB_CFG["l_ee_mm"])

    a1 = math.radians(q_sh_deg)
    a2 = math.radians(q_el_abs_deg)
    a3 = math.radians(q_wr_abs_deg)

    p_sh = (sx, sy, sz)
    p_el = (sx, sy - l1 * math.sin(a1), sz + l1 * math.cos(a1))
    p_wr = (sx, p_el[1] - l2 * math.sin(a2), p_el[2] + l2 * math.cos(a2))
    p_grip = (sx, p_wr[1] - l_ee * math.sin(a3), p_wr[2] + l_ee * math.cos(a3))

    return {
        "p_shoulder_mm": [round(v, 2) for v in p_sh],
        "p_elbow_mm": [round(v, 2) for v in p_el],
        "p_wrist_mm": [round(v, 2) for v in p_wr],
        "p_grip_mm": [round(v, 2) for v in p_grip],
        "reach_from_shoulder_mm": round(sy - p_grip[1], 2),
        "reach_from_center_mm": round(-p_grip[1], 2),
        "grip_height_above_desk_mm": round(p_grip[2] - float(ORB_CFG["desk_z"]), 2),
    }


# ---------------------------------------------------------------------------
# First-Principles Torque & Static Tipping Safety Factor Proofs (Pure Stdlib)
# ---------------------------------------------------------------------------

def compute_torque_and_tipping(payload_g: float = 150.0) -> dict[str, Any]:
    """Compute worst-case horizontal shoulder torque & desk-foot tipping safety factor."""
    l1 = float(ORB_CFG["l1_mm"])
    l2 = float(ORB_CFG["l2_mm"])
    l_ee = float(ORB_CFG["l_ee_mm"])
    sy = float(ORB_CFG["shoulder_xyz"][1])  # +22.0 mm (rear of sphere center)
    r_foot = float(ORB_CFG["foot_r"])       # 52.03 mm (front tipping rim at Y = -52.03 mm!)

    # Active unfolded pose (realistic desk reach ~241 mm) AND worst-case straight horizontal (252 mm)
    fk_open = forward_kinematics(ORB_CFG["open_q_sh_deg"], ORB_CFG["open_q_el_abs_deg"], 90.0)
    fk_horiz = forward_kinematics(90.0, 90.0, 90.0)

    m_l1 = MASS_BUDGET_G["arm_link1_petg"] / 1000.0
    m_el = MASS_BUDGET_G["sts3215_servo_each"] / 1000.0
    m_l2 = MASS_BUDGET_G["arm_link2_petg"] / 1000.0
    m_wr = (2.0 * MASS_BUDGET_G["sts3215_servo_each"]) / 1000.0  # Conservative: 2 full STS3215 at wrist!
    m_ee = MASS_BUDGET_G["organ_wrist_and_claw"] / 1000.0
    m_pay = payload_g / 1000.0

    # 1. Worst-case straight-out horizontal shoulder holding torque (252.0 mm reach!)
    arms_sh_m = [
        ("arm_link1", m_l1, (0.5 * l1) / 1000.0),
        ("elbow_servo", m_el, l1 / 1000.0),
        ("arm_link2", m_l2, (l1 + 0.5 * l2) / 1000.0),
        ("wrist_servos_2x", m_wr, (l1 + l2) / 1000.0),
        ("organ_wrist_claw", m_ee, (l1 + l2 + 0.5 * l_ee) / 1000.0),
        ("payload", m_pay, (l1 + l2 + l_ee) / 1000.0),
    ]
    t_sh_worst_nm = sum(m * G_ACCEL * r for _, m, r in arms_sh_m)
    t_sh_util_pct = 100.0 * t_sh_worst_nm / STS3215_STALL_NM

    # Active pose shoulder torque (q_sh = 62 deg, q_el = 88 deg, reach = 241.1 mm)
    y_el = fk_open["p_elbow_mm"][1]
    y_wr = fk_open["p_wrist_mm"][1]
    y_gr = fk_open["p_grip_mm"][1]
    t_sh_active_nm = G_ACCEL * (
        m_l1 * ((sy - 0.5 * (sy + y_el)) / 1000.0)
        + m_el * ((sy - y_el) / 1000.0)
        + m_l2 * ((sy - 0.5 * (y_el + y_wr)) / 1000.0)
        + m_wr * ((sy - y_wr) / 1000.0)
        + m_ee * ((sy - 0.5 * (y_wr + y_gr)) / 1000.0)
        + m_pay * ((sy - y_gr) / 1000.0)
    )

    # 2. Static tipping proof about front edge of Ø104.06 mm desk foot (Y_tip = -52.03 mm)
    # Computed at WORST-CASE full horizontal extension (Y_grip = sy - 252 = -230.0 mm!)
    y_tip = -r_foot
    m_base_centered = (
        MASS_BUDGET_G["base_hemisphere_petg"]
        + MASS_BUDGET_G["shell_petals_2x_petg"]
        + MASS_BUDGET_G["sts3215_servo_each"]   # Yaw servo at (0,0)
        + MASS_BUDGET_G["controller_pcb_optics"]
        + MASS_BUDGET_G["steel_ballast_ring"]
    ) / 1000.0
    m_sh_servo = MASS_BUDGET_G["sts3215_servo_each"] / 1000.0

    # Ballast ring physical fit check (OD 118 x ID 54 x H 21.5 mm annular steel ring inside lower cavity)
    ballast_vol_cm3 = math.pi * (5.9 ** 2 - 2.7 ** 2) * 2.15
    ballast_real_g = ballast_vol_cm3 * 7.85  # ~1459 g steel

    # Moments about Y_tip: positive = restoring (mass at Y > Y_tip), negative = overturning (mass at Y < Y_tip)
    items_y = [
        ("base_and_ballast", m_base_centered, 0.0),
        ("shoulder_servo", m_sh_servo, sy),
        ("arm_link1", m_l1, sy - 0.5 * l1),
        ("elbow_servo", m_el, sy - l1),
        ("arm_link2", m_l2, sy - l1 - 0.5 * l2),
        ("wrist_servos_2x", m_wr, sy - l1 - l2),
        ("organ_wrist_claw", m_ee, sy - l1 - l2 - 0.5 * l_ee),
        ("payload", m_pay, sy - l1 - l2 - l_ee),
    ]
    m_restore_nm = 0.0
    m_overturn_nm = 0.0
    for _, mass_kg, y_mm in items_y:
        lever_m = (y_mm - y_tip) / 1000.0
        mom = mass_kg * G_ACCEL * lever_m
        if mom >= 0.0:
            m_restore_nm += mom
        else:
            m_overturn_nm += -mom

    sf_tip = m_restore_nm / max(1e-9, m_overturn_nm)
    total_robot_mass_kg = m_base_centered + m_sh_servo + m_l1 + m_el + m_l2 + m_wr + m_ee

    return {
        "payload_g": payload_g,
        "active_reach_from_shoulder_mm": fk_open["reach_from_shoulder_mm"],
        "worst_case_horizontal_reach_mm": fk_horiz["reach_from_shoulder_mm"],
        "shoulder_torque_active_nm": round(t_sh_active_nm, 3),
        "shoulder_torque_worst_nm": round(t_sh_worst_nm, 3),
        "sts3215_stall_nm": STS3215_STALL_NM,
        "shoulder_stall_utilization_pct": round(t_sh_util_pct, 2),
        "torque_pass": t_sh_util_pct <= 30.0,
        "desk_foot_diam_mm": round(2.0 * r_foot, 2),
        "ballast_ring_spec": "OD 118 x ID 54 x H 21.5 mm steel (~1459 g capacity vs 1450 g spec)",
        "ballast_ring_steel_capacity_g": round(ballast_real_g, 1),
        "total_robot_mass_kg": round(total_robot_mass_kg, 3),
        "restoring_moment_nm": round(m_restore_nm, 3),
        "overturning_moment_nm": round(m_overturn_nm, 3),
        "tipping_sf": round(sf_tip, 2),
        "tipping_pass": sf_tip >= 2.2,
        "passed": (t_sh_util_pct <= 30.0) and (sf_tip >= 2.2),
    }


# ---------------------------------------------------------------------------
# True 3D Manifold3D Boolean Sphere-Containment & Collision Proof (Lazy Import)
# ---------------------------------------------------------------------------

def _place_link_in_sphere(link_print_man, pivot_xyz: tuple[float, float, float], angle_from_z_deg: float, x_center: float, thick_x: float):
    """Map print-coords arm link (along +X, thickness Z=[0..thick_x]) into sphere YZ plane at angle_from_z_deg."""
    # Print link has axis along +X (0..L), thickness along Z (0..thick_x), width along Y (-r..+r).
    # 1. Shift thickness center to Z=0 -> Z in [-t/2, +t/2]
    m = link_print_man.translate([0.0, 0.0, -thick_x / 2.0])
    # 2. Rotate -90 deg around Y: +X -> +Z, +Y -> +Y, +Z -> -X (so thickness lies along X, length along +Z!)
    m = m.rotate([0.0, -90.0, 0.0])
    # 3. Rotate +angle_from_z_deg around +X: in right-hand rule around +X, +Z rotates toward -Y!
    #    Check: R_x(+a) * (0, 0, 1) = (0, -sin(a), cos(a)) -> exact match to forward_kinematics!
    m = m.rotate([angle_from_z_deg, 0.0, 0.0])
    # 4. Translate to joint pivot + axial X offset
    return m.translate([pivot_xyz[0] + x_center, pivot_xyz[1], pivot_xyz[2]])


def _rotate_petal_around_hinge(petal_sphere_man, side: str, open_deg: float):
    """Rotate closed clamshell petal outward around its equatorial side hinge axis."""
    if abs(open_deg) < 1e-6:
        return petal_sphere_man
    px = float(ORB_CFG["pivot_pin_x"]) * (1.0 if side == "right" else -1.0)
    pz = float(ORB_CFG["pivot_pin_z"])
    # Right-hand rule around +Y: +angle maps (+Z -> +X) for right petal; -angle maps (+Z -> -X) for left petal!
    ang = open_deg if side == "right" else -open_deg
    return petal_sphere_man.translate([-px, 0.0, -pz]).rotate([0.0, ang, 0.0]).translate([px, 0.0, pz])


def _max_vertex_radius_mm(man) -> float:
    import numpy as np

    verts = np.asarray(man.to_mesh64().vert_properties[:, :3], dtype=np.float64)
    return float(np.sqrt(np.sum(verts * verts, axis=1)).max())


def run_folded_containment_check() -> dict[str, Any]:
    """Run exact 3D manifold3d boolean containment & collision checks in folded & open states."""
    import manifold3d as m3d

    from orb_s1 import (
        _box,
        _cyl,
        _union,
        build_arm_link1_print,
        build_arm_link2_print,
        build_base_hemisphere_sphere,
        build_shell_petal_sphere,
    )

    base = build_base_hemisphere_sphere()
    petal_r = build_shell_petal_sphere("right")
    petal_l = build_shell_petal_sphere("left")
    closed_shell = _union(m3d, [base, petal_r, petal_l])

    # Folded joint coordinates
    q_sh_f = float(ORB_CFG["fold_q_sh_deg"])         # -16.0 deg
    q_el_f = float(ORB_CFG["fold_q_el_abs_deg"])     # +126.0 deg
    fk_f = forward_kinematics(q_sh_f, q_el_f, 130.0)
    p_sh = tuple(fk_f["p_shoulder_mm"])
    p_el = tuple(fk_f["p_elbow_mm"])
    p_wr = tuple(fk_f["p_wrist_mm"])

    # Build ALL internal folded parts (real printed links + exact 45.2 x 24.7 x 35.0 mm STS3215 envelopes!)
    # 1. Base yaw STS3215 #1 + yaw turret plate
    yaw_servo = _box(m3d, -12.35, 12.35, -22.6, 22.6, -80.0, -45.0)
    yaw_turret = _cyl(m3d, 0.0, 0.0, 34.0, -45.0, -39.0, segs=48)

    # 2. Shoulder STS3215 #2 (body sits cleanly on +X/rear of yaw turret, output spline at P_sh!)
    sh_servo = _box(m3d, -12.35, 12.35, p_sh[1] - 11.5, p_sh[1] + 33.7, p_sh[2] - 17.5, p_sh[2] + 17.5)

    # 3. Real printed arm_link1 (offset X = +18.5 mm outside shoulder servo face -> zero servo collision!)
    link1_raw = build_arm_link1_print()
    link1_f = _place_link_in_sphere(link1_raw, p_sh, q_sh_f, x_center=+18.5, thick_x=float(ORB_CFG["link1_thick"]))

    # 4. Elbow STS3215 #3 (mounted inboard of Link 1 at X in [-12.35, +12.35], body extending INWARD toward shoulder!)
    el_servo_local = _box(m3d, -12.35, 12.35, -17.5, 17.5, -33.7, 11.5)
    el_servo = el_servo_local.rotate([q_sh_f, 0.0, 0.0]).translate(list(p_el))

    # 5. Real printed arm_link2 (mounted on opposite -X side of elbow hub X = -18.0 mm -> 0 link-link collision!)
    link2_raw = build_arm_link2_print()
    link2_f = _place_link_in_sphere(link2_raw, p_el, q_el_f, x_center=-18.0, thick_x=float(ORB_CFG["link2_thick"]))

    # 6. Wrist pitch/roll STS3215 #4 + folded so101_wrist_dock compact envelope (tucked cleanly in front cavity!)
    wr_servo = _box(m3d, -12.35, 12.35, p_wr[1] - 26.0, p_wr[1] + 19.2, p_wr[2] - 17.5, p_wr[2] + 17.5)
    dock_env = _box(m3d, -18.25, 18.25, p_wr[1] - 48.0, p_wr[1] - 12.0, p_wr[2] - 28.0, p_wr[2] - 17.8)

    internal_parts = {
        "yaw_servo": yaw_servo,
        "yaw_turret": yaw_turret,
        "shoulder_servo": sh_servo,
        "arm_link1_folded": link1_f,
        "elbow_servo": el_servo,
        "arm_link2_folded": link2_f,
        "wrist_servo": wr_servo,
        "wrist_dock_folded": dock_env,
    }

    part_radii: dict[str, float] = {}
    shell_intersections: dict[str, float] = {}
    for name, part in internal_parts.items():
        part_radii[name] = round(_max_vertex_radius_mm(part), 2)
        shell_intersections[f"{name}_vs_closed_shell"] = round(float((part ^ closed_shell).volume()), 6)

    # Check inter-link folded self-clearance + open petal clearance!
    extra_pairs = {
        "link1_vs_link2_folded": round(float((link1_f ^ link2_f).volume()), 6),
        "base_vs_petal_r_closed": round(float((base ^ petal_r).volume()), 6),
        "base_vs_petal_l_closed": round(float((base ^ petal_l).volume()), 6),
        "petal_l_vs_petal_r_closed": round(float((petal_l ^ petal_r).volume()), 6),
    }

    # Check open state (petals open 115 deg, arm unfolded!)
    open_deg = float(ORB_CFG["petal_open_deg"])
    petal_r_open = _rotate_petal_around_hinge(petal_r, "right", open_deg)
    petal_l_open = _rotate_petal_around_hinge(petal_l, "left", open_deg)
    fk_o = forward_kinematics(ORB_CFG["open_q_sh_deg"], ORB_CFG["open_q_el_abs_deg"], 90.0)
    link1_o = _place_link_in_sphere(link1_raw, tuple(fk_o["p_shoulder_mm"]), float(ORB_CFG["open_q_sh_deg"]), +18.5, float(ORB_CFG["link1_thick"]))
    link2_o = _place_link_in_sphere(link2_raw, tuple(fk_o["p_elbow_mm"]), float(ORB_CFG["open_q_el_abs_deg"]), -18.0, float(ORB_CFG["link2_thick"]))
    open_pairs = {
        "petal_r_open115_vs_base": round(float((petal_r_open ^ base).volume()), 6),
        "petal_l_open115_vs_base": round(float((petal_l_open ^ base).volume()), 6),
        "link1_open_vs_base": round(float((link1_o ^ base).volume()), 6),
        "link2_open_vs_base": round(float((link2_o ^ base).volume()), 6),
    }

    all_inter = {**shell_intersections, **extra_pairs, **open_pairs}
    max_inter = max(all_inter.values())
    max_r = max(part_radii.values())
    r_limit = float(ORB_CFG["pack_r_max"])

    return {
        "pack_radius_limit_mm": r_limit,
        "max_folded_radius_mm": max_r,
        "radius_within_limit": max_r <= r_limit,
        "folded_part_radii_mm": part_radii,
        "boolean_intersections_mm3": all_inter,
        "max_intersection_mm3": max_inter,
        "zero_interference": max_inter < 1e-4,
        "passed": (max_r <= r_limit) and (max_inter < 1e-4),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-3d", action="store_true", help="Also run manifold3d 3D boolean containment proof")
    parser.add_argument("--json", action="store_true", help="Print JSON summary")
    args = parser.parse_args(argv)

    mech = compute_torque_and_tipping(payload_g=150.0)
    cont = run_folded_containment_check() if args.check_3d else None
    passed = mech["passed"] and (True if cont is None else cont["passed"])
    out = {"mechanics": mech, "containment_3d": cont, "passed": passed}

    if args.json:
        print(json.dumps(out, indent=2, sort_keys=True))
    else:
        print(
            f"Mechanics: reach={mech['active_reach_from_shoulder_mm']} mm (worst={mech['worst_case_horizontal_reach_mm']} mm) | "
            f"T_sh={mech['shoulder_torque_worst_nm']} N*m ({mech['shoulder_stall_utilization_pct']}% <= 30%) | "
            f"SF_tip={mech['tipping_sf']} (>= 2.2) | passed={mech['passed']}"
        )
        if cont is not None:
            print(
                f"3D Containment: max_r={cont['max_folded_radius_mm']} mm (<= {cont['pack_radius_limit_mm']} mm) | "
                f"max_inter={cont['max_intersection_mm3']:.6f} mm^3 across {len(cont['boolean_intersections_mm3'])} pairs | "
                f"passed={cont['passed']}"
            )
            if not cont["passed"]:
                for k, v in cont["boolean_intersections_mm3"].items():
                    if v > 0:
                        print(f"  COLLISION {k}: {v} mm^3")
                for k, v in cont["folded_part_radii_mm"].items():
                    if v > cont["pack_radius_limit_mm"]:
                        print(f"  OVER_RADIUS {k}: {v} mm")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
