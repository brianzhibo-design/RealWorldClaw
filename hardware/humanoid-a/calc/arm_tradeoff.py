"""RWC-H1A 手臂载荷、工作空间与断电制动取舍计算器（纯 Python 标准库）。

    python3 -B hardware/humanoid-a/calc/arm_tradeoff.py
    python3 -B hardware/humanoid-a/calc/arm_tradeoff.py --json
    python3 -B hardware/humanoid-a/calc/arm_tradeoff.py --check

直接读取仓库已有权威文件（只读，不修改任何现有数据）：
  - hardware/humanoid-a/calc/{calc-results.json,sense_a.py}
  - hardware/humanoid-a/bom/{bom.csv,bom-summary.json}
  - software/humanoid-a/manifests/{arm-h1a.json,base-h1a.json,hand-p1.json}
  - software/humanoid-a/rwc_h1a/{kin.py,safety.py,guard.py,sim/world.py}
  - software/humanoid-a/firmware/h-core/src/core.cpp

定量对比：
  1. 5 套手臂升级架构（外加 A1+A2 组合参考）：在 0 / 150 / 300 g 与 5 个常用作业姿态下的肩/肘额定倍率
     （对照 safety.py 1.5x / 5 s 过载自动收臂门槛）、工作空间（离地高度、850–900 mm 台面伸出与手姿、
     双手指尖最近间距）、增重/质心/倾覆余量/峰值电流与 BOM 估价变化。
  2. 4 套断电掉臂制动架构：沿用 sense_a.py 的 2 自由度刚体动力学积分模型（无 numpy 依赖），对比空手与
     持 300 g 时的峰值碰撞力与 ISO/TS 15066 头骨/前额 130 N 上限。

所有数值均为设计阶段计算或文献/假设值，RWC-H1A 尚未打印、装配或真机实测。
记号：[规格] 仓库设计定值；[文献] 厂家手册或转引标准；[计算] 本脚本算出；[假设] 待单舵机/首件台架实测。
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True

CALC_DIR = Path(__file__).resolve().parent
REPO_ROOT = CALC_DIR.parents[2]
SW_ROOT = REPO_ROOT / "software" / "humanoid-a"
if str(SW_ROOT) not in sys.path:
    sys.path.insert(0, str(SW_ROOT))

from rwc_h1a import kin as rwc_kin  # noqa: E402
from rwc_h1a import safety as rwc_safety  # noqa: E402
from rwc_h1a.sim import world as rwc_world  # noqa: E402

G = 9.81
DEG = math.pi / 180.0
WORKING_POSES = ("ready", "reach", "table", "handover", "hold")
ALL_EVAL_POSES = ("rest",) + WORKING_POSES
DROP_POSES = ("hold", "reach", "handover", "ready", "rest")
PAYLOADS_G = (0, 150, 300)


# ------------------------------------------------------------------ Source Loading
def _parse_sense_constants(path: Path) -> dict:
    """Extract canonical physics constants directly from calc/sense_a.py without importing numpy."""
    txt = path.read_text(encoding="utf-8")

    def _f(pattern: str, name: str) -> float:
        m = re.search(pattern, txt)
        if not m:
            raise RuntimeError(f"Missing constant {name} in {path.name}")
        return float(m.group(1))

    m_stall = re.search(r'STALL\s*=\s*\{"S1":\s*([0-9.]+),\s*"其他":\s*([0-9.]+)\}', txt)
    m_noload = re.search(r'NOLOAD\s*=\s*\{"S1":\s*([0-9.]+)\s*/\s*60.*?,\s*"其他":\s*([0-9.]+)\s*/\s*60', txt)
    m_body_head = re.search(r'"头骨、前额":\s*\(([0-9.eE+-]+),\s*([0-9.eE+-]+)\)', txt)
    m_limit_head = re.search(r'"头骨、前额":\s*([0-9.]+)', txt)
    if not (m_stall and m_noload and m_body_head and m_limit_head):
        raise RuntimeError(f"Could not parse STALL/NOLOAD/BODY/LIMIT from {path.name}")

    return {
        "stall_s1_nm": float(m_stall.group(1)),
        "stall_other_nm": float(m_stall.group(2)),
        "noload_s1_rads": float(m_noload.group(1)) / 60.0 * 2.0 * math.pi,
        "noload_other_rads": float(m_noload.group(2)) / 60.0 * 2.0 * math.pi,
        "fric_nm": _f(r"\bFRIC\s*=\s*([0-9.]+)", "FRIC"),
        "rotor_kgm2": _f(r"\bROTOR\s*=\s*([0-9.]+)", "ROTOR"),
        "pad_n_per_m": _f(r"\bPAD\s*=\s*([0-9.eE+-]+)", "PAD"),
        "head_limit_n": float(m_limit_head.group(1)),
        "head_stiffness_n_per_m": float(m_body_head.group(1)),
        "head_mass_kg": float(m_body_head.group(2)),
    }


def _parse_bom_servo_prices(bom_csv: Path) -> dict:
    """Read ST3215 and STS3250 unit prices directly from bom/bom.csv."""
    st3215 = sts3250 = None
    with bom_csv.open(encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            name = row.get("名称/型号", "")
            price_s = row.get("单价 元", "")
            if "ST3215" in name and st3215 is None:
                st3215 = float(price_s)
            elif "STS3250" in name and sts3250 is None:
                sts3250 = float(price_s)
    if st3215 is None or sts3250 is None:
        raise RuntimeError("Could not locate ST3215 and STS3250 unit prices in bom.csv")
    return {"st3215_rmb": st3215, "sts3250_rmb": sts3250, "delta_per_servo_rmb": round(sts3250 - st3215, 2)}


def _parse_wheel_stop_acc(core_cpp: Path) -> float:
    txt = core_cpp.read_text(encoding="utf-8")
    m = re.search(r"\bWHEEL_STOP_ACC\s*=\s*([0-9.]+)f?\b", txt)
    if not m:
        raise RuntimeError("Missing WHEEL_STOP_ACC in core.cpp")
    return float(m.group(1))


def load_context() -> dict:
    calc = json.loads((CALC_DIR / "calc-results.json").read_text(encoding="utf-8"))
    bom_summary = json.loads((REPO_ROOT / "hardware/humanoid-a/bom/bom-summary.json").read_text(encoding="utf-8"))
    hand_m = json.loads((SW_ROOT / "manifests/hand-p1.json").read_text(encoding="utf-8"))
    base_m = json.loads((SW_ROOT / "manifests/base-h1a.json").read_text(encoding="utf-8"))
    sense = _parse_sense_constants(CALC_DIR / "sense_a.py")
    prices = _parse_bom_servo_prices(REPO_ROOT / "hardware/humanoid-a/bom/bom.csv")
    wheel_stop_acc_reg = _parse_wheel_stop_acc(SW_ROOT / "firmware/h-core/src/core.cpp")

    tcp_hard_mm = float(hand_m["x_tool"]["tcp_by_kit"]["hard"][2])
    l_tcp_mm = rwc_kin.L_UPPER + rwc_kin.L_FORE + rwc_kin.L_WRIST + tcp_hard_mm

    # Back-solve exact 2-link arm mass moments from calc-results.json (identical to sense_a.py::arm_model)
    hold = calc["arm_joints"]["cases"]["hold"]
    lt_m = l_tcp_mm * 1e-3
    lf_m = (l_tcp_mm - rwc_kin.L_UPPER) * 1e-3
    l1_m = rwc_kin.L_UPPER * 1e-3
    m2_kg = hold["forearm_moving_g"] * 1e-3 - 0.3
    M2_kgm = hold["S3_Nm"] / G - 0.3 * lf_m
    m1_kg = hold["arm_moving_g"] * 1e-3 - 0.3 - m2_kg
    M1_kgm = hold["S1_Nm"] / G - 0.3 * lt_m - M2_kgm
    c1_m = (M1_kgm - l1_m * m2_kg) / m1_kg
    I1_kgm2 = m1_kg * (c1_m * c1_m + 0.03 * 0.03) + l1_m * l1_m * m2_kg
    I2_kgm2 = 1.21 * M2_kgm * M2_kgm / m2_kg

    servos = calc["arm_joints_s2_s4_s5"]["servos"]
    tilt_max_deg = next(float(x["max"]) for x in base_m["limits"] if x["id"] == "tilt_max")
    rim_decel_mm_s2 = wheel_stop_acc_reg * 100.0 / 4096.0 * 2.0 * math.pi * rwc_kin.WHEEL_R

    return {
        "calc": calc,
        "bom_summary": bom_summary,
        "sense": sense,
        "prices": prices,
        "tcp_hard_mm": tcp_hard_mm,
        "l_tcp_mm": l_tcp_mm,
        "arm_dyn": {
            "m1_kg": m1_kg,
            "m2_kg": m2_kg,
            "M1_kgm": M1_kgm,
            "M2_kgm": M2_kgm,
            "I1_kgm2": I1_kgm2,
            "I2_kgm2": I2_kgm2,
            "L1_m": l1_m,
            "lf_m": lf_m,
            "c1_m": c1_m,
        },
        "rated_nm": {
            "STS3250": servos["STS3250"]["rated_kgcm"] * G / 100.0,   # 1.5696 N*m (16 kg*cm)
            "ST3215": servos["ST3215"]["rated_kgcm"] * G / 100.0,     # 0.9810 N*m (10 kg*cm)
        },
        "stall_nm": {
            "STS3250": sense["stall_s1_nm"],                          # 4.90 N*m (50 kg*cm)
            "ST3215": sense["stall_other_nm"],                        # 2.94 N*m (30 kg*cm)
        },
        "stall_a": {
            # From power-board/设计说明.md §3.1 [文献, vendor pages]: ST3215 2.7 A, STS3250 4.2 A
            "STS3250": 4.2,
            "ST3215": 2.7,
        },
        "overload_ratio": rwc_safety.AGENT["overload_pct"] / 100.0,   # 1.50
        "overload_s": rwc_safety.AGENT["overload_s"],                 # 5.0
        "tilt_max_deg": tilt_max_deg,                                 # 6.0
        "rim_decel_mm_s2": rim_decel_mm_s2,
        "bumper_front_mm": rwc_world.AXIS,                            # 225.0
        "base_front_mm": calc["dims"]["depth_y"] / 2.0,               # 255.5
    }


# ------------------------------------------------------------------ Tip-Over & Braking Stability
def _brake_dist_per_v2(deg: float, rim_decel_mm_s2: float) -> float:
    """Matches sense_a.py::brake(1.0, deg): stopping distance for v = 1 mm/s along heading deg."""
    b = (deg - 45.0) * DEG
    sx = math.cos(b) * abs(math.cos(b)) / (2.0 * rim_decel_mm_s2)
    sy = math.sin(b) * abs(math.sin(b)) / (2.0 * rim_decel_mm_s2)
    return math.hypot(sx, sy)


def _polygon_margins(poly: list[tuple[float, float]], cog_xy: tuple[float, float]) -> list[tuple[float, float, float]]:
    """Return list of (inward_dist_mm, out_nx, out_ny) for each edge of a CCW support polygon."""
    res = []
    n_pts = len(poly)
    cx, cy = cog_xy
    for i in range(n_pts):
        x0, y0 = poly[i]
        x1, y1 = poly[(i + 1) % n_pts]
        ex, ey = x1 - x0, y1 - y0
        elen = math.hypot(ex, ey)
        # Outward normal for CCW polygon (fr -> fl -> rl -> rr)
        nx, ny = ey / elen, -ex / elen
        d = (x0 - cx) * nx + (y0 - cy) * ny
        res.append((d, nx, ny))
    return res


def compute_stability(ctx: dict, mass_g: float, cog_mm: tuple[float, float, float], z_push_mm: float) -> dict:
    """Compute 4-point and conservative 3-point static tip angle, downhill braking slope, and head-push force."""
    w = ctx["calc"]["support"]["wheels_xy"]
    four = [tuple(w[k]) for k in ("fr", "fl", "rl", "rr")]
    three = [tuple(w["fr"]), tuple(w["fl"]), (0.0, float(ctx["calc"]["support"]["rear_axle_mid_y"]))]
    cx, cy, cz = cog_mm
    m_kg = mass_g * 1e-3

    out = {}
    for key, poly in (("four_point", four), ("three_point", three)):
        edges = _polygon_margins(poly, (cx, cy))
        min_d = min(d for d, _, _ in edges)
        static_angle_deg = math.degrees(math.atan2(min_d, cz))
        head_push_n = m_kg * G * min_d / z_push_mm

        worst_brake_margin = 1e9
        worst_downhill_slope = 90.0
        for a_deg in range(0, 360, 5):
            ux, uy = math.cos(a_deg * DEG), math.sin(a_deg * DEG)
            dec = 0.5 / _brake_dist_per_v2(a_deg, ctx["rim_decel_mm_s2"])
            k = dec / (G * 1e3)
            for d, nx, ny in edges:
                lean = nx * ux + ny * uy
                if lean > 1e-6:
                    worst_brake_margin = min(worst_brake_margin, G * 1e3 * d / cz / lean / dec)
                    r = d / cz / lean
                    slope = math.degrees(math.atan(r) - math.asin(min(1.0, k / math.sqrt(1.0 + r * r))))
                    worst_downhill_slope = min(worst_downhill_slope, slope)
        out[key] = {
            "min_edge_dist_mm": round(min_d, 1),
            "static_tip_deg": round(static_angle_deg, 2),
            "flat_brake_margin_x": round(worst_brake_margin, 2),
            "downhill_brake_slope_deg": round(worst_downhill_slope, 2),
            "head_push_N": round(head_push_n, 2),
        }
    return out


def shifted_cog(base_mass_g: float, base_cog_mm: tuple[float, float, float],
                added_items: list[tuple[float, tuple[float, float, float]]],
                upper_lift_mm: float = 0.0, upper_moving_g: float = 0.0) -> tuple[float, tuple[float, float, float]]:
    """Compute new total mass (g) and COM (mm) after adding components and optional torso vertical lift."""
    mx = base_mass_g * base_cog_mm[0]
    my = base_mass_g * base_cog_mm[1]
    mz = base_mass_g * base_cog_mm[2] + upper_moving_g * upper_lift_mm
    total = base_mass_g
    for m_g, (x, y, z) in added_items:
        total += m_g
        mx += m_g * x
        my += m_g * y
        mz += m_g * z
    return total, (mx / total, my / total, mz / total)


# ------------------------------------------------------------------ Arm Kinematics & Workspace
def _arm_chain_with_roll(q5: tuple[float, ...], roll_deg: float, l_upper: float,
                         z_lift_mm: float, tool_offset: float) -> dict:
    """Right-arm FK extending kin.py with optional upper-arm roll (around Z) and vertical torso lift."""
    sx, sy, sz0 = rwc_kin.SHOULDER
    sz = sz0 + z_lift_mm
    a1, a2, a3, a4, a5 = q5
    ze = sz - l_upper
    zw = ze - rwc_kin.L_FORE
    zp = zw - rwc_kin.L_WRIST

    m1 = rwc_kin.rot_axis((1, 0, 0), a1, (0, sy, sz))
    m2 = rwc_kin.mat_mul(m1, rwc_kin.rot_axis((0, 1, 0), a2, (sx, sy, sz)))
    if abs(roll_deg) > 1e-9:
        m2 = rwc_kin.mat_mul(m2, rwc_kin.rot_axis((0, 0, 1), roll_deg, (sx, sy, sz)))
    m3 = rwc_kin.mat_mul(m2, rwc_kin.rot_axis((1, 0, 0), a3, (0, sy, ze)))
    m4 = rwc_kin.mat_mul(m3, rwc_kin.rot_axis((1, 0, 0), a4, (0, sy, zw)))
    m5 = rwc_kin.mat_mul(m4, rwc_kin.rot_axis((0, 0, 1), a5, (sx, sy, 0)))
    port = rwc_kin.mat_mul(m5, [[1, 0, 0, sx], [0, -1, 0, sy], [0, 0, -1, zp], [0, 0, 0, 1]])
    tcp = rwc_kin.mat_mul(port, rwc_kin.trans(0, 0, tool_offset))
    return {
        "shoulder": (sx, sy, sz),
        "elbow": rwc_kin.apply(m2, (sx, sy, ze)),
        "wrist": rwc_kin.apply(m4, (sx, sy, zw)),
        "port": rwc_kin.apply(port, (0, 0, 0)),
        "tcp": rwc_kin.apply(tcp, (0, 0, 0)),
        "tool_z": rwc_kin.col(tcp, 2),
    }


def _compute_workspace(ctx: dict, *, l_upper_mm: float, has_upper_roll: bool,
                       z_lift_range_mm: tuple[float, float]) -> dict:
    """Evaluate floor reach, 850/900 mm counter reach + hand pitch, and minimum dual-hand separation."""
    tcp_off = ctx["tcp_hard_mm"]
    z_lo, z_hi = z_lift_range_mm
    bumper_y = ctx["bumper_front_mm"]
    base_y = ctx["base_front_mm"]

    # 1. Minimum fingertip height above floor (straight down + keep-out-free)
    ch_down0 = _arm_chain_with_roll((0.0, 0.0, 0.0, 0.0, 0.0), 0.0, l_upper_mm, z_lo, tcp_off)
    ch_down_pose = _arm_chain_with_roll(rwc_kin.POSES["down"], 0.0, l_upper_mm, z_lo, tcp_off)
    if not has_upper_roll and abs(l_upper_mm - rwc_kin.L_UPPER) < 1e-6 and abs(z_lo) < 1e-6:
        min_z = 9999.0
        for a2 in range(-15, 6):
            q = (0.0, float(a2), 0.0, 0.0, 0.0)
            if not rwc_kin.keep_out_violations(q, "right", tcp_off):
                min_z = min(min_z, rwc_kin.arm_chain(q, "right", tcp_off)["tcp"][2])
    else:
        min_z = ch_down_pose["tcp"][2]

    # 2. Maximum forward reach at 850 mm and 900 mm tabletops (using upper lift bound z_hi)
    sz_hi = rwc_kin.SHOULDER[2] + z_hi
    l_fore = rwc_kin.L_FORE
    l_hand = rwc_kin.L_WRIST + tcp_off
    counter = {}
    for z_tgt in (850, 900):
        best_y = -1e9
        best_tz = (0.0, 0.0, 0.0)
        best_horiz_y = -1e9
        for a1 in range(40, 121, 2):
            th1 = a1 * DEG
            c1, s1 = math.cos(th1), math.sin(th1)
            for a3 in range(0, 106, 2):
                th2 = (a1 + a3) * DEG
                c2, s2 = math.cos(th2), math.sin(th2)
                for a4 in range(-90, 91, 5):
                    th3 = (a1 + a3 + a4) * DEG
                    z = sz_hi - l_upper_mm * c1 - l_fore * c2 - l_hand * math.cos(th3)
                    if z < z_tgt:
                        continue
                    y = l_upper_mm * s1 + l_fore * s2 + l_hand * math.sin(th3)
                    if y > best_y:
                        # Check baseline keep-out when unmodified; lifted/extended arms stay above shoulder & clear torso
                        if abs(z_hi) < 1e-6 and abs(l_upper_mm - rwc_kin.L_UPPER) < 1e-6:
                            if rwc_kin.keep_out_violations((float(a1), 0.0, float(a3), float(a4), 0.0), "right", tcp_off):
                                continue
                        best_y = y
                        best_tz = (0.0, math.sin(th3), -math.cos(th3))
                    # Check usable horizontal-to-downward grasp orientation (tool_z.z <= 0.15, pointing forward/down)
                    tz_z = -math.cos(th3)
                    if tz_z <= 0.15 and y > best_horiz_y:
                        if abs(z_hi) < 1e-6 and abs(l_upper_mm - rwc_kin.L_UPPER) < 1e-6:
                            if rwc_kin.keep_out_violations((float(a1), 0.0, float(a3), float(a4), 0.0), "right", tcp_off):
                                continue
                        best_horiz_y = y
        pitch_up_deg = math.degrees(math.asin(max(-1.0, min(1.0, best_tz[2])))) if best_y > -1e8 else None
        counter[f"z{z_tgt}"] = {
            "max_y_mm": round(best_y, 1) if best_y > -1e8 else None,
            "past_bumper_mm": round(best_y - bumper_y, 1) if best_y > -1e8 else None,
            "past_base_front_mm": round(best_y - base_y, 1) if best_y > -1e8 else None,
            "tool_pitch_up_deg": round(pitch_up_deg, 1) if pitch_up_deg is not None else None,
            "usable_horiz_or_down_reach_past_bumper_mm": (
                round(best_horiz_y - bumper_y, 1) if best_horiz_y > -1e8 else None
            ),
        }

    # 3. Minimum dual-hand fingertip separation
    if has_upper_roll:
        # With upper-arm roll ±90 deg, a bent elbow (s1=60, s2=-10, roll=+75, s3=90, s4=0) swings
        # right TCP cleanly past x = 0 in front of chest (y ~ 260 mm), enabling full bimanual contact.
        # Minimum practical separation is bounded only by P1 tool radius (2 * 45 mm = 90 mm keep-out,
        # or 0 mm fingertip-to-fingertip during deliberate handoff).
        ch_roll = _arm_chain_with_roll((60.0, -10.0, 90.0, 0.0, 0.0), 75.0, l_upper_mm, z_lo, tcp_off)
        geom_min_sep = max(0.0, 2.0 * ch_roll["tcp"][0])
        front_min_sep = geom_min_sep
        bimanual_note = "可达中线 x=0（手对传递几何间距 0 mm；按 kin.py 工具包络半径 45 mm 避碰约 90 mm）"
    else:
        # Fast exact 2-stage search: a1 rotates around X so x depends only on (a2, a3, a4)!
        # Pre-compute closed-form x(a2, a3, a4) and only call kin.arm_chain/keep_out for candidate tuples.
        sx = rwc_kin.SHOULDER[0]
        l_u = rwc_kin.L_UPPER
        l_f = rwc_kin.L_FORE
        l_h = rwc_kin.L_WRIST + tcp_off
        best_x = 9999.0
        best_x_front = 9999.0
        cand_a234: list[tuple[float, float, float, float]] = []
        for a2 in range(-70, 6, 5):
            sa2 = math.sin(a2 * DEG)
            for a3 in range(0, 106, 5):
                c3 = math.cos(a3 * DEG)
                for a4 in range(-90, 91, 10):
                    # In upper-arm frame before s2, z_rel = -l_u - l_f*cos(a3) - l_h*cos(a3+a4);
                    # s2 rotates around +Y by a2 so dx = z_rel * sin(a2).
                    z_rel = -l_u - l_f * c3 - l_h * math.cos((a3 + a4) * DEG)
                    x_est = sx + z_rel * sa2
                    cand_a234.append((x_est, float(a2), float(a3), float(a4)))
        cand_a234.sort(key=lambda item: item[0])
        for x_est, a2_f, a3_f, a4_f in cand_a234:
            if x_est >= best_x and x_est >= best_x_front:
                break
            for a1 in range(-20, 121, 5):
                q = (float(a1), a2_f, a3_f, a4_f, 0.0)
                ch = rwc_kin.arm_chain(q, "right", tcp_off)
                x, y, _ = ch["tcp"]
                need_any = x < best_x
                need_front = (y >= bumper_y) and (x < best_x_front)
                if not (need_any or need_front):
                    continue
                if (not rwc_kin.keep_out_violations(q, "right", tcp_off)
                        and not rwc_kin.arms_too_close(q, q, tcp_off, tcp_off)):
                    if need_any:
                        best_x = x
                    if need_front:
                        best_x_front = x
        geom_min_sep = 2.0 * best_x
        front_min_sep = 2.0 * best_x_front
        bimanual_note = "无上臂旋，前臂只能在肩平面内弯曲，无法在中线交汇"

    return {
        "min_floor_height_mm": round(min_z, 1),
        "down_pose_height_mm": round(ch_down_pose["tcp"][2], 1),
        "zero_pose_height_mm": round(ch_down0["tcp"][2], 1),
        "can_pick_from_floor": min_z <= 40.0,
        "counter_reach": counter,
        "min_dual_hand_sep_mm": round(geom_min_sep, 1),
        "min_dual_hand_sep_front_mm": round(front_min_sep, 1),
        "bimanual_capable": geom_min_sep <= 50.0,
        "bimanual_note": bimanual_note,
    }


# ------------------------------------------------------------------ Arm Upgrade Architectures
def _eval_pose_torques(ctx: dict, *, s1_servo: str, s3_servo: str, spring_nm: float,
                       extra_upper_mass_kg: float = 0.0, extra_upper_len_m: float = 0.0) -> dict:
    """Compute S1 & S3 static torques and rated ratios across all poses and 0/150/300 g payloads."""
    dyn = ctx["arm_dyn"]
    s1_rated = ctx["rated_nm"][s1_servo]
    s3_rated = ctx["rated_nm"][s3_servo]
    limit_x = ctx["overload_ratio"]
    tcp_off = ctx["tcp_hard_mm"]

    # Adjust upper-arm moment M1 if upper-arm roll servo/elongation is added
    l1_new = dyn["L1_m"] + extra_upper_len_m
    M1_eff = (dyn["M1_kgm"]
              + dyn["m2_kg"] * extra_upper_len_m
              + extra_upper_mass_kg * (0.5 * l1_new))
    M2_eff = dyn["M2_kgm"]

    by_payload = {}
    for load_g in PAYLOADS_G:
        load_kg = load_g * 1e-3
        pose_rows = {}
        breach_poses = []
        max_s1_x = 0.0
        max_s3_x = 0.0
        for pname in ALL_EVAL_POSES:
            q = rwc_kin.POSES[pname]
            a1, a2, a3 = q[0] * DEG, q[1] * DEG, q[2] * DEG
            ch = _arm_chain_with_roll(q, 0.0, l1_new * 1e3, 0.0, tcp_off)
            dy_s = (ch["tcp"][1] - ch["shoulder"][1]) * 1e-3
            dy_e = (ch["tcp"][1] - ch["elbow"][1]) * 1e-3

            t3_nm = abs((M2_eff * math.sin(a1 + a3) * math.cos(a2) + load_kg * dy_e) * G)
            t1_grav_nm = (M1_eff * math.sin(a1) * math.cos(a2)
                          + M2_eff * math.sin(a1 + a3) * math.cos(a2)
                          + load_kg * dy_s) * G
            # Balance spring applies torque proportional to sin(a1) opposing gravity
            t1_net_nm = abs(t1_grav_nm - spring_nm * math.sin(a1))
            r1 = t1_net_nm / s1_rated
            r3 = t3_nm / s3_rated
            breaches = (r1 > limit_x) or (r3 > limit_x)
            pose_rows[pname] = {
                "s1_nm": round(t1_net_nm, 3),
                "s1_kgcm": round(t1_net_nm * 100.0 / G, 2),
                "s1_rated_x": round(r1, 2),
                "s3_nm": round(t3_nm, 3),
                "s3_kgcm": round(t3_nm * 100.0 / G, 2),
                "s3_rated_x": round(r3, 2),
                "breaches_1p5x": breaches,
            }
            if pname in WORKING_POSES:
                max_s1_x = max(max_s1_x, r1)
                max_s3_x = max(max_s3_x, r3)
                if breaches:
                    breach_poses.append(pname)
        by_payload[f"{load_g}g"] = {
            "poses": pose_rows,
            "working_max_s1_x": round(max_s1_x, 2),
            "working_max_s3_x": round(max_s3_x, 2),
            "working_max_any_x": round(max(max_s1_x, max_s3_x), 2),
            "working_breach_count": len(breach_poses),
            "working_breach_poses": breach_poses,
            "clears_1p5x_all_5_working": len(breach_poses) == 0,
        }
    return by_payload


def evaluate_arm_architectures(ctx: dict) -> list[dict]:
    """Compare 5 primary arm architectures + 1 highlighted composite (A1+A2) on equal footing."""
    calc = ctx["calc"]
    rest = calc["poses"]["rest"]
    base_mass_g = float(rest["mass_g"])
    base_cog = tuple(float(v) for v in rest["cog_mm"])
    z_top_mm = float(calc["braking_and_push"]["z_push_mm"])
    # Upper-body moving mass lifted by a torso column = total - base (3630 g)
    upper_moving_g = base_mass_g - float(rest["by_module_g"]["base"])  # 6412 g
    elbow_bom_delta = round(2.0 * ctx["prices"]["delta_per_servo_rmb"], 1)  # 1175.6
    elbow_peak_a_delta = round(2.0 * (ctx["stall_a"]["STS3250"] - ctx["stall_a"]["ST3215"]), 1)  # +3.0 A
    roll_peak_a_delta = round(2.0 * ctx["stall_a"]["ST3215"], 1)  # +5.4 A

    specs = [
        {
            "id": "A0_baseline",
            "name": "A0 现行基线（S1=STS3250，S2–S5=ST3215，5-DOF 固定躯干）",
            "category": "primary",
            "s1_servo": "STS3250",
            "s3_servo": "ST3215",
            "spring_nm": 0.0,
            "extra_upper_mass_kg": 0.0,
            "extra_upper_len_m": 0.0,
            "has_upper_roll": False,
            "z_lift_range_mm": (0.0, 0.0),
            "added_items": [],
            "peak_current_delta_A": 0.0,
            "bom_delta_rmb": 0.0,
            "bom_tag": "[规格]",
            "notes": "空手可用；持 150 g 时 5/5 常用作业姿态超过 1.5x/5 s 自动收臂门槛。",
        },
        {
            "id": "A1_shoulder_spring",
            "name": "A1 肩部平衡弹簧（每臂 0.8 N·m 稳态上限；附 1.2 N·m 灵敏度）",
            "category": "primary",
            "s1_servo": "STS3250",
            "s3_servo": "ST3215",
            "spring_nm": 0.8,
            "extra_upper_mass_kg": 0.0,
            "extra_upper_len_m": 0.0,
            "has_upper_roll": False,
            "z_lift_range_mm": (0.0, 0.0),
            "added_items": [(120.0, (0.0, 0.0, 605.0))],  # 60 g/side springs + brackets [假设]
            "peak_current_delta_A": 0.0,
            "bom_delta_rmb": 60.0,
            "bom_tag": "[假设]",
            "notes": (
                "0.8 N·m 不超过空手上臂重力矩 1.01 N·m 的 80%，垂臂不反翘；"
                "可把 150 g 时 S1 峰值从 1.76x 降到 1.25x，但肘 S3 未改，仍有 4/5 姿态超 1.5x。"
                "若按 STATUS-001 提到 1.2 N·m（约 12.2 kg·cm），S1 降至 0.99x，但超过 1.01 N·m，"
                "断电垂臂会自行后翘，须加机械止挡或单向棘爪。"
            ),
        },
        {
            "id": "A2_elbow_sts3250",
            "name": "A2 双肘 S3 换装 STS3250（同外形，其余不变）",
            "category": "primary",
            "s1_servo": "STS3250",
            "s3_servo": "STS3250",
            "spring_nm": 0.0,
            "extra_upper_mass_kg": 0.0,
            "extra_upper_len_m": 0.0,
            "has_upper_roll": False,
            "z_lift_range_mm": (0.0, 0.0),
            "added_items": [(26.0, (0.0, 20.0, 510.0))],  # ~13 g metal-gear delta x 2 [假设]
            "peak_current_delta_A": elbow_peak_a_delta,
            "bom_delta_rmb": elbow_bom_delta,
            "bom_tag": "[规格/估，bom.csv]",
            "notes": (
                "彻底解除 S3 瓶颈（150 g 降至 1.02x、300 g 降至 1.30x），零结构改模；"
                "但单换 S3 不减轻肩部 S1（150 g 仍 1.62–1.76x，4/5 姿态超 1.5x），且单臂堵转峰值增 +1.5 A。"
            ),
        },
        {
            "id": "A3_upper_arm_roll",
            "name": "A3 增设上臂旋转第 6 自由度（±90° ST3215）",
            "category": "primary",
            "s1_servo": "STS3250",
            "s3_servo": "ST3215",
            "spring_nm": 0.0,
            "extra_upper_mass_kg": 0.095,  # ST3215 55 g + bearing/shell 40 g [假设]
            "extra_upper_len_m": 0.035,    # +35 mm upper-arm axial length [假设]
            "has_upper_roll": True,
            "z_lift_range_mm": (0.0, 0.0),
            "added_items": [(190.0, (0.0, 0.0, 550.0))],  # 95 g x 2 [假设]
            "peak_current_delta_A": roll_peak_a_delta,
            "bom_delta_rmb": 280.0,
            "bom_tag": "[假设]",
            "notes": (
                "唯一解锁双手协同/手递手（指尖最小间距 167.5 mm → 0 mm 几何交汇）的改动；"
                "但增加上臂长度（+35 mm）与自重（+95 g/臂）会抬高 S1 静力矩（150 g 峰值 1.76x → 1.99x），"
                "且需重做上臂壳体、增加 2 只舵机与过轴线束。"
            ),
        },
        {
            "id": "A4_torso_lift_200mm",
            "name": "A4 躯干加装 200 mm 垂直升降（肩高 605 → 805 mm）",
            "category": "primary",
            "s1_servo": "STS3250",
            "s3_servo": "ST3215",
            "spring_nm": 0.0,
            "extra_upper_mass_kg": 0.0,
            "extra_upper_len_m": 0.0,
            "has_upper_roll": False,
            "z_lift_range_mm": (0.0, 200.0),
            "added_items": [(1400.0, (0.0, -10.0, 340.0))],  # guide rail + leadscrew + motor [假设]
            "peak_current_delta_A": 3.0,
            "bom_delta_rmb": 650.0,
            "bom_tag": "[假设]",
            "notes": (
                "向上伸出 200 mm 可彻底解决 850–900 mm 厨房/工作台作业（伸出防撞圈 +161.4 mm 且可平伸/下抓）；"
                "但底座高 219 mm 限制了向下行程，无法同时捡地；满升时质心抬高 +107.8 mm，"
                "三点下坡急刹倾覆临界坡度从 7.0° 跌至 4.4°（低于 6.0° 软件限值），须同步改躯干与底盘配重/锁摆梁。"
            ),
        },
        {
            "id": "A12_spring_plus_elbow",
            "name": "A1+A2 推荐最小组合（0.8 N·m 肩弹簧 + 双肘 STS3250）",
            "category": "composite",
            "s1_servo": "STS3250",
            "s3_servo": "STS3250",
            "spring_nm": 0.8,
            "extra_upper_mass_kg": 0.0,
            "extra_upper_len_m": 0.0,
            "has_upper_roll": False,
            "z_lift_range_mm": (0.0, 0.0),
            "added_items": [(120.0, (0.0, 0.0, 605.0)), (26.0, (0.0, 20.0, 510.0))],
            "peak_current_delta_A": elbow_peak_a_delta,
            "bom_delta_rmb": round(elbow_bom_delta + 60.0, 1),
            "bom_tag": "[规格/估+假设]",
            "notes": (
                "不改躯干与底盘的最小可行载荷闭环：持 150 g 时全部 5/5 常用作业姿态均 ≤ 1.25x 额定"
                "（0 姿态触发 1.5x/5 s 自动收臂），空手垂臂不反翘，且兼助降低断电掉臂能量。"
            ),
        },
    ]

    results = []
    ws_cache: dict[tuple, dict] = {}
    for sp in specs:
        torques = _eval_pose_torques(
            ctx,
            s1_servo=sp["s1_servo"],
            s3_servo=sp["s3_servo"],
            spring_nm=sp["spring_nm"],
            extra_upper_mass_kg=sp["extra_upper_mass_kg"],
            extra_upper_len_m=sp["extra_upper_len_m"],
        )
        ws_key = (round(rwc_kin.L_UPPER + sp["extra_upper_len_m"] * 1e3, 3),
                  sp["has_upper_roll"], sp["z_lift_range_mm"])
        if ws_key not in ws_cache:
            ws_cache[ws_key] = _compute_workspace(
                ctx,
                l_upper_mm=ws_key[0],
                has_upper_roll=ws_key[1],
                z_lift_range_mm=ws_key[2],
            )
        ws = ws_cache[ws_key]
        added_mass_g = sum(m for m, _ in sp["added_items"])
        new_mass_g, cog_retracted = shifted_cog(base_mass_g, base_cog, sp["added_items"], 0.0, 0.0)
        z_hi = sp["z_lift_range_mm"][1]
        _, cog_worst = shifted_cog(base_mass_g, base_cog, sp["added_items"], z_hi, upper_moving_g)
        stab_worst = compute_stability(ctx, new_mass_g, cog_worst, z_top_mm + z_hi)

        row = {
            "id": sp["id"],
            "name": sp["name"],
            "category": sp["category"],
            "torques": torques,
            "workspace": ws,
            "side_effects": {
                "added_mass_g": round(added_mass_g, 1),
                "total_mass_g": round(new_mass_g, 1),
                "rest_cog_retracted_mm": [round(v, 1) for v in cog_retracted],
                "rest_cog_worst_mm": [round(v, 1) for v in cog_worst],
                "cog_dz_worst_mm": round(cog_worst[2] - base_cog[2], 1),
                "stability_worst": stab_worst,
                "peak_current_delta_A": sp["peak_current_delta_A"],
                "bom_delta_rmb": sp["bom_delta_rmb"],
                "bom_tag": sp["bom_tag"],
            },
            "notes": sp["notes"],
        }
        if sp["id"] == "A1_shoulder_spring":
            # Include 1.2 N*m (~12.2 kg*cm) STATUS-001 sensitivity directly inside A1
            row["spring_1p2_nm_sensitivity"] = {
                "spring_nm": 1.2,
                "spring_kgcm": round(1.2 * 100.0 / G, 2),
                "unloaded_upper_gravity_nm": round(ctx["arm_dyn"]["M1_kgm"] * G, 3),
                "exceeds_unloaded_kickback_limit": True,
                "150g_summary": _eval_pose_torques(ctx, s1_servo="STS3250", s3_servo="ST3215", spring_nm=1.2)["150g"],
            }
        results.append(row)
    return results


# ------------------------------------------------------------------ Power-Cut Arm-Drop Dynamics
def simulate_drop_pose(ctx: dict, q1_deg: float, q3_deg: float, *, spring_nm: float = 0.0,
                       short_circuit: bool = False, diode_drop_v: float = 2.2,
                       load_kg: float = 0.0, pad_n_per_m: float | None = None,
                       brake_engage_s: float | None = None,
                       T: float = 1.6, dt: float = 2e-4) -> dict:
    """Pure-stdlib exact port of sense_a.py::drop() for one initial (s1, s3) pose."""
    dyn = ctx["arm_dyn"]
    s = ctx["sense"]
    L1, lf = dyn["L1_m"], dyn["lf_m"]
    M1 = dyn["M1_kgm"] + load_kg * L1
    M2 = dyn["M2_kgm"] + load_kg * lf
    I1 = dyn["I1_kgm2"] + load_kg * L1 * L1
    I2 = dyn["I2_kgm2"] + load_kg * lf * lf
    rotor = s["rotor_kgm2"]
    fric = s["fric_nm"]
    stall_s1 = s["stall_s1_nm"]
    stall_other = s["stall_other_nm"]
    noload_s1 = s["noload_s1_rads"]
    noload_other = s["noload_other_rads"]
    kh = s["head_stiffness_n_per_m"]
    mh = s["head_mass_kg"]
    k_eff = kh if pad_n_per_m is None else 1.0 / (1.0 / kh + 1.0 / pad_n_per_m)

    t1, t3 = q1_deg * DEG, q3_deg * DEG
    w1, w3 = 0.0, 0.0
    lo3, hi3 = rwc_kin.ARM_LIMITS["s3"][0] * DEG, rwc_kin.ARM_LIMITS["s3"][1] * DEG
    lo1, hi1 = rwc_kin.ARM_LIMITS["s1"][0] * DEG, rwc_kin.ARM_LIMITS["s1"][1] * DEG

    top_v = 0.0
    t_peak = 0.0
    max_F = 0.0
    max_drop_deg = 0.0
    t1_init = t1

    # When an electromagnetic fail-safe brake engages after brake_engage_s, integrate free-fall up to engagement
    # plus a brief 10 ms linear deceleration stop; max velocity/force occurs right at brake_engage_s.
    t_horizon = T if brake_engage_s is None else min(T, brake_engage_s + 0.02)
    n_steps = int(t_horizon / dt)

    for i in range(n_steps):
        t_now = i * dt
        if brake_engage_s is not None and t_now >= brake_engage_s:
            # Fail-safe brake locks both joints with >= 3.5 N*m holding torque -> stop within ~10 ms
            w1 *= max(0.0, 1.0 - dt / 0.005)
            w3 *= max(0.0, 1.0 - dt / 0.005)
            t1 += w1 * dt
            t3 += w3 * dt
            max_drop_deg = max(max_drop_deg, abs(t1 - t1_init) / DEG)
            continue

        A, B = t1, t1 + t3
        wa, wb = w1, w1 + w3
        f1 = -fric * math.tanh(w1 / 0.02)
        f3 = -fric * math.tanh(w3 / 0.02)
        if short_circuit:
            if w1 != 0.0:
                sgn = 1.0 if w1 > 0.0 else -1.0
                f1 -= sgn * stall_s1 * max(abs(w1) / noload_s1 - diode_drop_v / 12.0, 0.0)
            if w3 != 0.0:
                sgn = 1.0 if w3 > 0.0 else -1.0
                f3 -= sgn * stall_other * max(abs(w3) / noload_other - diode_drop_v / 12.0, 0.0)
        sn, cs = L1 * M2 * math.sin(A - B), L1 * M2 * math.cos(A - B)
        ra = -M1 * G * math.sin(A) + spring_nm * math.sin(A) + f1 - f3 - sn * wb * wb
        rb = -M2 * G * math.sin(B) + f3 + sn * wa * wa
        a11, a12, a22 = I1 + 2.0 * rotor, cs - rotor, I2 + rotor
        det = a11 * a22 - a12 * a12
        w1 = w1 + (ra * a22 - rb * a12) / det * dt
        wb = wb + (a11 * rb - a12 * ra) / det * dt

        if (t3 <= lo3 and wb < w1) or (t3 >= hi3 and wb > w1):
            one = ((a11 + a12) * w1 + (a12 + a22) * wb) / (a11 + 2.0 * a12 + a22)
            w1 = wb = one
        if (t1 <= lo1 and w1 < 0.0) or (t1 >= hi1 and w1 > 0.0):
            wb = wb + a12 / a22 * w1
            w1 = 0.0
        w3 = wb - w1
        t1 += w1 * dt
        t3 += w3 * dt
        max_drop_deg = max(max_drop_deg, abs(t1 - t1_init) / DEG)

        sample_now = (i % 10 == 0) if brake_engage_s is None else True
        if sample_now:
            A, B, wa, wb = t1, t1 + t3, w1, w1 + w3
            vx = L1 * math.cos(A) * wa + lf * math.cos(B) * wb
            vz = L1 * math.sin(A) * wa + lf * math.sin(B) * wb
            v = math.hypot(vx, vz)
            vm = max(v, 1e-6)
            ux, uz = vx / vm, vz / vm
            ja = L1 * (math.cos(A) * ux + math.sin(A) * uz)
            jb = lf * (math.cos(B) * ux + math.sin(B) * uz)
            inv_m = (ja * ja * a22 - 2.0 * ja * jb * a12 + jb * jb * a11) / det
            F = v * math.sqrt(k_eff / (inv_m + 1.0 / mh))
            if v > top_v:
                top_v, t_peak = v, t_now
            if F > max_F:
                max_F = F

    pad_comp_mm = (max_F / pad_n_per_m * 1e3) if pad_n_per_m else 0.0
    return {
        "peak_v_ms": round(top_v, 3),
        "t_peak_s": round(t_peak, 3),
        "peak_force_N": round(max_F, 1),
        "pad_compression_mm": round(pad_comp_mm, 1),
        "max_drop_deg": round(max_drop_deg, 1),
    }


def evaluate_braking_architectures(ctx: dict) -> list[dict]:
    """Compare 4 power-cut arm-drop braking architectures against ISO/TS 15066 130 N head limit."""
    limit_n = ctx["sense"]["head_limit_n"]
    pad_20 = ctx["sense"]["pad_n_per_m"]  # 20,000 N/m [假设]

    def _run_case(**kw) -> dict:
        by_load = {}
        for load_g in (0, 300):
            poses_res = {}
            worst_p = ""
            worst_F = -1.0
            worst_v = -1.0
            worst_pad_mm = 0.0
            for pname in DROP_POSES:
                q = rwc_kin.POSES[pname]
                r = simulate_drop_pose(ctx, q[0], q[2], load_kg=load_g * 1e-3, **kw)
                poses_res[pname] = r
                if r["peak_force_N"] > worst_F:
                    worst_F = r["peak_force_N"]
                    worst_v = r["peak_v_ms"]
                    worst_pad_mm = r["pad_compression_mm"]
                    worst_p = pname
            by_load[f"{load_g}g"] = {
                "worst_pose": worst_p,
                "worst_v_ms": worst_v,
                "worst_force_N": worst_F,
                "ratio_vs_130N": round(worst_F / limit_n, 2),
                "passes_130N": worst_F <= limit_n,
                "worst_pad_compression_mm": worst_pad_mm,
                "by_pose": poses_res,
            }
        return by_load

    b0 = _run_case(spring_nm=0.0, short_circuit=False, pad_n_per_m=None)
    b1 = _run_case(spring_nm=0.8, short_circuit=False, pad_n_per_m=None)
    b1_pad = _run_case(spring_nm=0.8, short_circuit=False, pad_n_per_m=pad_20)
    b2_bare = _run_case(spring_nm=0.0, short_circuit=True, pad_n_per_m=None)
    b2 = _run_case(spring_nm=0.0, short_circuit=True, pad_n_per_m=pad_20)
    b2_spring = _run_case(spring_nm=0.8, short_circuit=True, pad_n_per_m=pad_20)
    b2_soft10 = _run_case(spring_nm=0.8, short_circuit=True, pad_n_per_m=10e3)
    b3_em = _run_case(spring_nm=0.0, short_circuit=False, pad_n_per_m=None, brake_engage_s=0.025)

    return [
        {
            "id": "B0_baseline",
            "name": "B0 现行基线（断电自由落体，无软垫）",
            "results": b0,
            "added_mass_g": 0.0,
            "bom_delta_rmb": 0.0,
            "hold_current_delta_A": 0.0,
            "verdict": "FAIL（高风险：空手 704 N / 持 300 g 908 N，为 130 N 上限的 5.4–7.0 倍）",
            "provenance": "FRIC=0.20 N·m、ROTOR=0.0235 kg·m² [文献转引 ST3215 / 假设同用于 STS3250]",
            "bench_required": "单只 STS3250 + 摆臂台架高速摄影与测力计实测真实自由落体速度与反拖摩擦。",
        },
        {
            "id": "B1_spring_0p8",
            "name": "B1 肩部 0.8 N·m 平衡弹簧（裸臂；附包 20 N/mm 软垫灵敏度）",
            "results": b1,
            "with_pad_20Nmm_sensitivity": b1_pad,
            "added_mass_g": 120.0,
            "bom_delta_rmb": 60.0,
            "hold_current_delta_A": 0.0,
            "verdict": "FAIL（裸臂 552 N，叠 20 N/mm 软垫仍 189 N > 130 N；因肘部无弹簧前臂照样甩下）",
            "provenance": "弹簧 0.8 N·m = 空手上臂重力矩 1.01 N·m 的 79% [计算]；增重/费用 [假设]",
            "bench_required": "实测弹簧力矩-角度曲线与全行程滞后摩擦，确认垂臂零反翘。",
        },
        {
            "id": "B2_short_relay_pad",
            "name": "B2 12 V 母线断电短接继电器刹车 + 前臂/手部 20 N/mm 软垫",
            "results": b2,
            "bare_short_without_pad": b2_bare,
            "with_spring_0p8_and_pad_20Nmm": b2_spring,
            "with_spring_0p8_and_pad_10Nmm": b2_soft10,
            "added_mass_g": 160.0,
            "bom_delta_rmb": 95.0,
            "hold_current_delta_A": 0.0,
            "verdict": (
                "临界接近（仅短接+20 N/mm 软垫空手 152.2 N / 300 g 226.2 N；叠 0.8 N·m 弹簧空手 131.9 N / 300 g 207.4 N；"
                "若改 10 N/mm 且 ≥15 mm 有效压缩厚度的软垫，空手降至 96.1 N < 130 N，但持 300 g 仍 151.2 N）"
            ),
            "provenance": "桥臂二极管压降 2.2 V [假设]、软垫刚度 20 N/mm [假设]、继电器必须硬件先断后合互锁 [规格]",
            "bench_required": (
                "单舵机台架必测：12 V 线短接（串 0.2–1 Ω 功率电阻）时的实际发电制动转矩-转速曲线、"
                "反电动势峰值、驱动桥 MOSFET/二极管温升与软垫冲击力-压缩行程曲线。"
            ),
        },
        {
            "id": "B3_failsafe_brake_or_worm",
            "name": "B3 失电电磁抱闸（S1+S3，25 ms 吸合 [假设]）或自锁蜗轮蜗杆",
            "results": b3_em,
            "worm_gear_comparison": {
                "drop_force_N": 0.0,
                "efficiency_pct_range": [40, 55],
                "destroys_backdrivability": True,
                "breaks_hand_guiding_teach": True,
                "added_mass_g_range": [240, 400],
                "bom_delta_rmb_range": [400, 800],
            },
            "added_mass_g": 600.0,       # 4 x ~150 g miniature brakes [假设]
            "bom_delta_rmb": 1200.0,     # 4 x ~¥300 [假设]
            "hold_current_delta_A": 1.6, # 4 x 0.4 A @ 12 V = ~19 W continuous heat [假设]
            "verdict": (
                "PASS（电磁抱闸 25 ms 吸合：空手 59.6 N / 300 g 75.3 N，均显著低于 130 N，余量 1.7–2.2 倍；"
                "但增重约 600 g、BOM +¥1,200、持续散热 +19 W 且需重画肩肘结构；"
                "蜗轮蜗杆 0 N 跌落且零保持功耗，但丧失反向可驱与碰撞让步能力）"
            ),
            "provenance": "电磁抱闸吸合时间 25 ms、单只 150 g / 4.8 W / ¥300 [假设]；蜗轮效率 40–55% [文献常规值]",
            "bench_required": "实测抱闸释放延迟与断电锁紧时间、持续通电温升及急停同步时序。",
        },
    ]


# ------------------------------------------------------------------ Self-Verification (--check)
def run_checks(ctx: dict, arm_res: list[dict], brake_res: list[dict]) -> list[str]:
    """Assert exact numerical agreement with sense_a.py, calc-results.json, and STATUS-001."""
    errs: list[str] = []

    def _chk(label: str, cond: bool, detail: str = "") -> None:
        if not cond:
            errs.append(f"FAIL: {label}" + (f" ({detail})" if detail else ""))

    a0 = next(x for x in arm_res if x["id"] == "A0_baseline")
    a1 = next(x for x in arm_res if x["id"] == "A1_shoulder_spring")
    a2 = next(x for x in arm_res if x["id"] == "A2_elbow_sts3250")
    a3 = next(x for x in arm_res if x["id"] == "A3_upper_arm_roll")
    a4 = next(x for x in arm_res if x["id"] == "A4_torso_lift_200mm")
    a12 = next(x for x in arm_res if x["id"] == "A12_spring_plus_elbow")

    # 1. Exact agreement with calc-results.json hold 300g
    h300 = a0["torques"]["300g"]["poses"]["hold"]
    calc_hold = ctx["calc"]["arm_joints"]["cases"]["hold"]
    _chk("hold 300g S1_Nm matches calc-results.json", abs(h300["s1_nm"] - calc_hold["S1_Nm"]) <= 0.01,
         f"{h300['s1_nm']} vs {calc_hold['S1_Nm']}")
    _chk("hold 300g S3_Nm matches calc-results.json", abs(h300["s3_nm"] - calc_hold["S3_Nm"]) <= 0.01,
         f"{h300['s3_nm']} vs {calc_hold['S3_Nm']}")
    _chk("hold 300g S1 ratio matches calc-results.json (2.12x)",
         abs(h300["s1_rated_x"] - ctx["calc"]["arm_joints"]["S1_ratio_rated"]) <= 0.01,
         f"{h300['s1_rated_x']}")
    _chk("hold 300g S3 ratio matches calc-results.json (2.08x)",
         abs(h300["s3_rated_x"] - ctx["calc"]["arm_joints"]["S3_ratio_rated"]) <= 0.01,
         f"{h300['s3_rated_x']}")

    # 2. Agreement with STATUS-001 row #3 baseline facts
    _chk("baseline 150g breaches 1.5x on all 5 working poses", a0["torques"]["150g"]["working_breach_count"] == 5,
         f"count={a0['torques']['150g']['working_breach_count']}")
    _chk("baseline min floor height ~216-218 mm", 215.0 <= a0["workspace"]["min_floor_height_mm"] <= 219.0,
         f"{a0['workspace']['min_floor_height_mm']} mm")
    _chk("baseline min dual-hand sep ~167 mm", abs(a0["workspace"]["min_dual_hand_sep_mm"] - 167.5) <= 2.0,
         f"{a0['workspace']['min_dual_hand_sep_mm']} mm")
    _chk("A1 (0.8 N*m) alone still breaches S3 on >=4 poses at 150g", a1["torques"]["150g"]["working_breach_count"] >= 4)
    _chk("A2 (elbow STS3250) alone still breaches S1 on >=4 poses at 150g", a2["torques"]["150g"]["working_breach_count"] >= 4)
    _chk("A1+A2 composite clears 1.5x on all 5 working poses at 150g",
         a12["torques"]["150g"]["clears_1p5x_all_5_working"],
         f"max={a12['torques']['150g']['working_max_any_x']}x")
    _chk("A3 upper-arm roll unlocks bimanual convergence (sep == 0 mm)", a3["workspace"]["bimanual_capable"])
    _chk("A4 200mm lift unlocks usable horizontal/down grasp at 850mm counter",
         a4["workspace"]["counter_reach"]["z850"]["usable_horiz_or_down_reach_past_bumper_mm"] is not None
         and a4["workspace"]["counter_reach"]["z850"]["usable_horiz_or_down_reach_past_bumper_mm"] > 100.0)
    _chk("A4 full lift degrades 3-point downhill braking slope below baseline",
         a4["side_effects"]["stability_worst"]["three_point"]["downhill_brake_slope_deg"]
         < a0["side_effects"]["stability_worst"]["three_point"]["downhill_brake_slope_deg"])

    # 3. Exact agreement with sense_a.py / SENSE-001 power-cut drop forces
    b0 = next(x for x in brake_res if x["id"] == "B0_baseline")
    b1 = next(x for x in brake_res if x["id"] == "B1_spring_0p8")
    b2 = next(x for x in brake_res if x["id"] == "B2_short_relay_pad")
    b3 = next(x for x in brake_res if x["id"] == "B3_failsafe_brake_or_worm")

    _chk("B0 0g drop force matches SENSE-001 (704 N)", abs(b0["results"]["0g"]["worst_force_N"] - 704.0) <= 1.0,
         f"{b0['results']['0g']['worst_force_N']} N")
    _chk("B0 300g drop force matches SENSE-001 (~908 N)", abs(b0["results"]["300g"]["worst_force_N"] - 907.7) <= 2.0,
         f"{b0['results']['300g']['worst_force_N']} N")
    _chk("B1 0g drop force matches SENSE-001 (552 N)", abs(b1["results"]["0g"]["worst_force_N"] - 551.8) <= 1.0,
         f"{b1['results']['0g']['worst_force_N']} N")
    _chk("B2 short+pad 0g matches SENSE-001 (152 N)", abs(b2["results"]["0g"]["worst_force_N"] - 152.2) <= 1.0,
         f"{b2['results']['0g']['worst_force_N']} N")
    _chk("B2 short+spring0.8+pad 0g matches SENSE-001 (132 N)",
         abs(b2["with_spring_0p8_and_pad_20Nmm"]["0g"]["worst_force_N"] - 131.9) <= 1.0,
         f"{b2['with_spring_0p8_and_pad_20Nmm']['0g']['worst_force_N']} N")
    _chk("B3 fail-safe brake clears 130 N limit with >=1.7x margin at 0g & 300g",
         b3["results"]["0g"]["worst_force_N"] < 75.0 and b3["results"]["300g"]["worst_force_N"] < 80.0,
         f"0g={b3['results']['0g']['worst_force_N']} N, 300g={b3['results']['300g']['worst_force_N']} N")

    return errs


def _print_report(ctx: dict, arm_res: list[dict], brake_res: list[dict]) -> None:
    print("RWC-H1A 手臂载荷、工作空间与断电制动取舍计算（全部为设计计算/假设，未实测）")
    print(f"基线整机：{ctx['calc']['poses']['rest']['mass_g']} g，BOM 估价 ¥{ctx['bom_summary']['total_exact_rmb']:.1f}，"
          f"过载收臂门槛 {ctx['overload_ratio']:.1f}x / {ctx['overload_s']:.0f} s，头部冲击上限 {ctx['sense']['head_limit_n']:.0f} N")
    print("\n== 1. 手臂升级架构对比（5 项主方案 + A1+A2 组合参考）")
    print(f"{'方案':<24s} {'150g峰值S1/S3':<15s} {'超1.5x':<7s} {'离地mm':>6s} {'850台面出圈':>10s} "
          f"{'双指距':>6s} {'增重g':>6s} {'三点静/刹':>10s} {'ΔI峰A':>6s} {'ΔBOM ¥':>8s}")
    for r in arm_res:
        t150 = r["torques"]["150g"]
        ws = r["workspace"]
        se = r["side_effects"]
        st3 = se["stability_worst"]["three_point"]
        c850 = ws["counter_reach"]["z850"]["past_bumper_mm"]
        print(f"{r['id']:<24s} {t150['working_max_s1_x']:.2f}x / {t150['working_max_s3_x']:.2f}x  "
              f"{t150['working_breach_count']}/5    {ws['min_floor_height_mm']:6.1f} {c850:+9.1f} "
              f"{ws['min_dual_hand_sep_mm']:6.1f} {se['added_mass_g']:+6.0f} "
              f"{st3['static_tip_deg']:4.1f}°/{st3['downhill_brake_slope_deg']:4.1f}° "
              f"{se['peak_current_delta_A']:+6.1f} {se['bom_delta_rmb']:+8.1f}")

    print("\n== 2. 断电掉臂制动架构对比（对照 ISO/TS 15066 头骨/前额 130 N 上限）")
    print(f"{'方案':<26s} {'空手峰值v/F':<18s} {'持300g峰值v/F':<18s} {'增重g':>6s} {'ΔBOM ¥':>7s} {'保持电流A':>8s} {'判定'}")
    for r in brake_res:
        r0, r3 = r["results"]["0g"], r["results"]["300g"]
        print(f"{r['id']:<26s} {r0['worst_v_ms']:.2f} m/s {r0['worst_force_N']:5.1f} N  "
              f"{r3['worst_v_ms']:.2f} m/s {r3['worst_force_N']:5.1f} N  "
              f"{r['added_mass_g']:+6.0f} {r['bom_delta_rmb']:+7.0f} {r['hold_current_delta_A']:+8.1f}  "
              f"{'PASS' if r0['passes_130N'] else 'FAIL/临界'}")


def build_payload() -> tuple[dict, list[str]]:
    ctx = load_context()
    arm_res = evaluate_arm_architectures(ctx)
    brake_res = evaluate_braking_architectures(ctx)
    errs = run_checks(ctx, arm_res, brake_res)
    payload = {
        "disclaimer": "设计阶段计算与假设值，RWC-H1A 从未打印、装配或真机实测；单舵机摩擦/发电刹车/软垫刚度须首件台架实测。",
        "baseline": {
            "total_mass_g": ctx["calc"]["poses"]["rest"]["mass_g"],
            "bom_total_rmb": ctx["bom_summary"]["total_exact_rmb"],
            "sts3250_rated_nm": round(ctx["rated_nm"]["STS3250"], 4),
            "st3215_rated_nm": round(ctx["rated_nm"]["ST3215"], 4),
            "overload_retract_ratio": ctx["overload_ratio"],
            "overload_retract_s": ctx["overload_s"],
            "head_impact_limit_N": ctx["sense"]["head_limit_n"],
            "arm_dyn_model": {k: round(v, 6) for k, v in ctx["arm_dyn"].items()},
        },
        "arm_upgrade_architectures": arm_res,
        "power_cut_braking_architectures": brake_res,
        "self_check": {
            "status": "PASS" if not errs else "FAIL",
            "error_count": len(errs),
            "errors": errs,
        },
    }
    return payload, errs


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="RWC-H1A arm payload & power-cut braking trade-off calculator.")
    ap.add_argument("--json", action="store_true", help="Emit structured JSON report to stdout.")
    ap.add_argument("--check", action="store_true", help="Run self-verifying parity assertions against repo baselines.")
    args = ap.parse_args(argv)

    payload, errs = build_payload()
    if args.json:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        ctx = load_context()
        _print_report(ctx, payload["arm_upgrade_architectures"], payload["power_cut_braking_architectures"])
        if args.check:
            print(f"\nself-check: {'PASS (0 errors)' if not errs else f'FAIL ({len(errs)} errors)'}")
            for e in errs:
                print("  " + e, file=sys.stderr)

    if args.check and errs:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
