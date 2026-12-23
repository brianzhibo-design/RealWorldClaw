"""RWC-H1A STATUS-001 四项跨文档冲突自动化核查器（纯 Python 标准库）。

    python3 -B hardware/humanoid-a/calc/status_conflicts.py
    python3 -B hardware/humanoid-a/calc/status_conflicts.py --report
    python3 -B hardware/humanoid-a/calc/status_conflicts.py --json
    python3 -B hardware/humanoid-a/calc/status_conflicts.py --check
    python3 -B hardware/humanoid-a/calc/status_conflicts.py --fail-on-open

动态解析仓库现行文件，逐条核对 RWC-H1A-STATUS-001「要先定下来的四件事」的真实数值与精确 file:line 出处：
  1. 肩俯仰 s1 行程（软件/清单/固件 [-20°, +120°] vs bom/cables.csv [-45°, +180°]）
  2. T1 触控笔笔尖接地（passive-id-board 原理图 R1=0 Ω 直连 USB_GND vs FH-001 §5.4 100 kΩ–1 MΩ + TVS）
  3. 散热计算电池电流（calc 峰值 15 A vs PR-001 §3.2 12 V 峰值和 27 A）
  4. 「持续作业 ≤ 150 g」口径 vs 5 个常用作业姿态静力矩及 safety.py 1.5x / 5 s 自动收臂规则

退出码约定：
  - 默认 / --report / --json：实时审计模式，输出精确 file:line 引用与当前状态，成功审计后返回 0；
  - --check：验证 4 项解析器均命中真实仓库文件与行号且与 STATUS-001 索引同步（零失效正则/断引），返回 0；
  - --fail-on-open：若存在任意 OPEN 冲突则返回 1（供未来冻结门禁使用）。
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
for p in (str(CALC_DIR), str(SW_ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)

import arm_tradeoff  # noqa: E402
from rwc_h1a import kin as rwc_kin  # noqa: E402
from rwc_h1a import safety as rwc_safety  # noqa: E402


# ------------------------------------------------------------------ Helpers
def _rel(path: Path) -> str:
    return path.relative_to(REPO_ROOT).as_posix()


def _find_line(path: Path, pattern: str, *, flags: int = 0) -> tuple[int, str, re.Match[str]]:
    """Find first matching line (1-indexed) in a UTF-8 file; raise RuntimeError if missing."""
    rx = re.compile(pattern, flags)
    for idx, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        m = rx.search(line)
        if m:
            return idx, line.strip(), m
    raise RuntimeError(f"Pattern {pattern!r} not found in {_rel(path)}")


def _solve_chimney_dt(power_w: float, thermal: dict, area_scale: float = 1.0) -> float:
    """Invert calc-report §10 natural-convection chimney equation: P = K * dT^(3/2)."""
    rho = float(thermal["rho_kgm3"])
    cp = float(thermal["cp_JkgK"])
    cd = float(thermal["Cd"])
    a_eq_m2 = float(thermal["areas_cm2"]["series_eq"]) * 1e-4 * area_scale
    dh_m = float(thermal["stack_height_mm"]) * 1e-3
    t_amb = float(thermal["T_amb_ref_K"])
    k = rho * cp * cd * a_eq_m2 * math.sqrt(2.0 * 9.81 * dh_m / t_amb)
    return (power_w / k) ** (2.0 / 3.0)


# ------------------------------------------------------------------ 4 Live Audits
def audit_conflict_1_shoulder_range() -> dict:
    """1. Shoulder pitch s1 range: software/manifest/firmware vs bom/cables.csv."""
    kin_path = SW_ROOT / "rwc_h1a/kin.py"
    man_path = SW_ROOT / "manifests/arm-h1a.json"
    fw_path = SW_ROOT / "firmware/h-core/src/manifest_tables.hpp"
    cab_path = REPO_ROOT / "hardware/humanoid-a/bom/cables.csv"

    kin_ln, _, _ = _find_line(kin_path, r'"s1":\s*\(')
    kin_s1 = tuple(float(v) for v in rwc_kin.ARM_LIMITS["s1"])

    man_ln, _, _ = _find_line(man_path, r'"id":\s*"s1_range"')
    arm_m = json.loads(man_path.read_text(encoding="utf-8"))
    man_lim = next(x for x in arm_m["limits"] if x["id"] == "s1_range")
    man_s1 = (float(man_lim["min"]), float(man_lim["max"]))

    fw_ln, _, m_fw = _find_line(fw_path, r'\{"s1_range",\s*([-+0-9.]+),\s*([-+0-9.]+)')
    fw_s1 = (float(m_fw.group(1)), float(m_fw.group(2)))

    cab_ln, cab_txt, m_cab = _find_line(cab_path, r"肩俯仰\s*([-+0-9.]+)°?\s*[~–-]\s*\+?([-+0-9.]+)°?")
    cab_s1 = (float(m_cab.group(1)), float(m_cab.group(2)))
    cab_code = cab_txt.split(",", 1)[0]

    sw_consistent = (kin_s1 == man_s1 == fw_s1)
    aligned = sw_consistent and (kin_s1 == cab_s1)
    return {
        "id": "C1_shoulder_pitch_range",
        "status_001_item": 1,
        "title": "肩俯仰 s1 关节行程（软件/清单/固件 vs 线束表 cables.csv）",
        "status": "RESOLVED" if aligned else "OPEN",
        "citations": [
            {"side": "software", "ref": f"{_rel(kin_path)}:{kin_ln}", "value": list(kin_s1), "unit": "deg"},
            {"side": "manifest", "ref": f"{_rel(man_path)}:{man_ln}", "value": list(man_s1), "unit": "deg"},
            {"side": "firmware", "ref": f"{_rel(fw_path)}:{fw_ln}", "value": list(fw_s1), "unit": "deg"},
            {"side": "harness_bom", "ref": f"{_rel(cab_path)}:{cab_ln}", "cable": cab_code, "value": list(cab_s1), "unit": "deg"},
        ],
        "delta": {
            "software_span_deg": round(kin_s1[1] - kin_s1[0], 1),
            "harness_span_deg": round(cab_s1[1] - cab_s1[0], 1),
            "span_diff_deg": round((cab_s1[1] - cab_s1[0]) - (kin_s1[1] - kin_s1[0]), 1),
            "software_triple_aligned": sw_consistent,
        },
        "recommendation": (
            "以软件/清单/固件 [-20°, +120°]（跨度 140°）为权威口径冻结；"
            "同步修订 bom/cables.csv W32 标注并复算过轴盘线余量（140° 比 225° 所需余量更小，不致拉断）。"
        ),
    }


def audit_conflict_2_stylus_grounding() -> dict:
    """2. T1 stylus tip grounding: passive-id-board schematic (0 ohm direct) vs FH-001 §5.4 (100k-1M + TVS)."""
    build_path = REPO_ROOT / "hardware/humanoid-a/electronics/passive-id-board/tools/build.py"
    bom_path = REPO_ROOT / "hardware/humanoid-a/electronics/passive-id-board/exports/bom-draft.csv"
    doc_path = REPO_ROOT / "hardware/humanoid-a/electronics/passive-id-board/设计说明.md"
    fh_path = SW_ROOT / "docs/RWC-H1A-FH-001_可换面部与手部.md"

    b_ln, _, m_r1 = _find_line(build_path, r'b\.Rh\("R1",\s*"([^"]+)"')
    r1_val = m_r1.group(1)

    bom_ln = None
    bom_r1_val = None
    with bom_path.open(encoding="utf-8", newline="") as f:
        for idx, row in enumerate(csv.DictReader(f), start=2):
            if row.get("designators") == "R1":
                bom_ln = idx
                bom_r1_val = row.get("value", "")
                break
    if bom_ln is None:
        raise RuntimeError(f"R1 row not found in {_rel(bom_path)}")

    doc_ln, _, _ = _find_line(doc_path, r"R1\s*0\s*Ω")
    fh_ln, _, m_fh = _find_line(fh_path, r"(100\s*kΩ[–-]1\s*MΩ).*?(TVS)")

    # Check if schematic still uses 0R direct jumper and has no ESD diode tied to J2 tip pad
    build_txt = build_path.read_text(encoding="utf-8")
    is_zero_ohm = r1_val.startswith("0R") or r1_val == "0"
    has_tip_tvs = bool(re.search(r"ESD.*TIP|TVS.*TIP|D2.*TIP|J2.*ESD", build_txt, re.I))
    aligned = (not is_zero_ohm) and has_tip_tvs

    return {
        "id": "C2_stylus_tip_grounding",
        "status_001_item": 2,
        "title": "T1 触控笔笔尖接地（无源识别小板 0 Ω 直连 USB_GND vs FH-001 §5.4 限流电阻 + TVS）",
        "status": "RESOLVED" if aligned else "OPEN",
        "citations": [
            {"side": "schematic_generator", "ref": f"{_rel(build_path)}:{b_ln}", "value": r1_val, "tip_tvs_present": has_tip_tvs},
            {"side": "schematic_bom", "ref": f"{_rel(bom_path)}:{bom_ln}", "value": bom_r1_val},
            {"side": "board_design_doc", "ref": f"{_rel(doc_path)}:{doc_ln}", "value": "R1 0 Ω -> USB_GND"},
            {"side": "manual_fh001_s5_4", "ref": f"{_rel(fh_path)}:{fh_ln}", "value": f"{m_fh.group(1)} + {m_fh.group(2)}"},
        ],
        "delta": {
            "schematic_r1_is_0_ohm": is_zero_ohm,
            "schematic_has_tip_tvs": has_tip_tvs,
            "fh001_requirement": "串联 100 kΩ–1 MΩ 限流电阻 + TVS 至电源地/机壳地",
        },
        "recommendation": (
            "PCB 冻结前二选一闭合：推荐在 passive-id-board 原理图给 J2 预留 0402 串联电阻位（实测容性屏触发门槛，"
            "在 10 kΩ–100 kΩ 与 0 Ω 间定值）并在 J2 对 GND 加一颗低电容 TVS（如 ESD5Z6.0T1G），"
            "同时令 FH-001 §5.4 与原理图完全一致。"
        ),
    }


def audit_conflict_3_thermal_current() -> dict:
    """3. Thermal calculation peak battery current (15 A) vs PR-001 §3.2 12 V peak current sum (27 A)."""
    calc_json_path = CALC_DIR / "calc-results.json"
    calc_md_path = CALC_DIR / "calc-report.md"
    pr_path = SW_ROOT / "docs/RWC-H1A-PR-001_接口与通信协议.md"

    calc = json.loads(calc_json_path.read_text(encoding="utf-8"))
    th = calc["thermal"]
    peak = th["cases"]["peak"]
    i_bat_thermal = float(peak["I_bat_A"])
    r_bat = float(th["R_bat_ohm"])
    i2r_15 = float(peak["battery_I2R_W"])
    p_peak_90 = float(peak["by_eta"]["eta_90"]["P_total_W"])
    p_peak_85 = float(peak["by_eta"]["eta_85"]["P_total_W"])
    dt_15_90 = float(peak["by_eta"]["eta_90"]["dT_K"])

    # Locate exact line in calc-results.json for peak I_bat_A and in calc-report.md for peak row & §16 item 11
    cj_ln, _, _ = _find_line(calc_json_path, r'"I_bat_A":\s*15\.0')
    cm_th_ln, _, _ = _find_line(calc_md_path, r"\|\s*峰值90%\s*\|.*?15\.0/9\.00")
    cm_s16_ln, _, m_s16 = _find_line(calc_md_path, r"12 V 稳态和\s*([0-9.]+)\s*A、峰值和\s*([0-9.]+)\s*A")
    s16_steady_a, s16_peak_a = float(m_s16.group(1)), float(m_s16.group(2))

    # Parse PR-001 §3.2 module current table dynamically
    pr_lines = pr_path.read_text(encoding="utf-8").splitlines()
    pr_table_start = None
    mod_12v_peak_ma: dict[str, tuple[int, float, float]] = {}
    for idx, line in enumerate(pr_lines, start=1):
        if "| 模块 | 5 V 稳态/峰值 mA | 12 V 稳态/峰值 mA |" in line:
            pr_table_start = idx
            continue
        if pr_table_start and line.startswith("|"):
            cols = [c.strip() for c in line.strip("|").split("|")]
            if len(cols) >= 3 and "/" in cols[2]:
                st_s, pk_s = [x.strip() for x in cols[2].split("/", 1)]
                mod_12v_peak_ma[cols[0]] = (idx, float(st_s), float(pk_s))
        elif pr_table_start and mod_12v_peak_ma and not line.startswith("|"):
            break

    head_pk = mod_12v_peak_ma["头"][2] / 1e3
    arm_pk = mod_12v_peak_ma["臂"][2] / 1e3
    base_pk = mod_12v_peak_ma["底盘（含感知系统）"][2] / 1e3
    p1_pk = mod_12v_peak_ma["夹爪"][2] / 1e3
    pr_12v_peak_no_hands = round(head_pk + 2.0 * arm_pk + base_pk, 2)       # 3 + 16 + 8 = 27.0 A
    pr_12v_peak_with_hands = round(pr_12v_peak_no_hands + 2.0 * p1_pk, 2)   # 32.0 A

    # Re-evaluate chimney thermal impact at 27 A battery current [计算]
    i2r_27 = round(pr_12v_peak_no_hands ** 2 * r_bat, 2)
    extra_w = i2r_27 - i2r_15
    p_27_90 = round(p_peak_90 + extra_w, 2)
    p_27_85 = round(p_peak_85 + extra_w, 2)
    dt_27_90 = round(_solve_chimney_dt(p_27_90, th, 1.0), 1)
    dt_27_90_half = round(_solve_chimney_dt(p_27_90, th, 0.5), 1)
    dt_27_85_half = round(_solve_chimney_dt(p_27_85, th, 0.5), 1)

    aligned = abs(i_bat_thermal - pr_12v_peak_no_hands) <= 0.5
    return {
        "id": "C3_thermal_peak_current",
        "status_001_item": 3,
        "title": "躯干散热峰值电池电流（calc-report §10 按 15 A vs PR-001 §3.2 12 V 峰值和 27 A）",
        "status": "RESOLVED" if aligned else "OPEN",
        "citations": [
            {"side": "thermal_json", "ref": f"{_rel(calc_json_path)}:{cj_ln}", "value_A": i_bat_thermal, "battery_I2R_W": i2r_15},
            {"side": "thermal_report_s10", "ref": f"{_rel(calc_md_path)}:{cm_th_ln}", "value_A": i_bat_thermal, "dT_K_eta90": dt_15_90},
            {"side": "current_table_pr001", "ref": f"{_rel(pr_path)}:{pr_table_start}", "sum_12v_peak_no_hands_A": pr_12v_peak_no_hands,
             "sum_12v_peak_with_2xP1_A": pr_12v_peak_with_hands},
            {"side": "calc_report_s16_note", "ref": f"{_rel(calc_md_path)}:{cm_s16_ln}", "steady_12v_A": s16_steady_a, "peak_12v_A": s16_peak_a},
        ],
        "delta": {
            "current_ratio": round(pr_12v_peak_no_hands / i_bat_thermal, 2),
            "battery_I2R_at_15A_W": i2r_15,
            "battery_I2R_at_27A_W": i2r_27,
            "extra_heat_W": round(extra_w, 2),
            "P_total_eta90_at_27A_W": p_27_90,
            "dT_eta90_at_27A_K": dt_27_90,
            "T_air_25C_at_27A_C": round(25.0 + dt_27_90, 1),
            "T_air_25C_half_blocked_eta90_C": round(25.0 + dt_27_90_half, 1),
            "T_air_25C_half_blocked_eta85_C": round(25.0 + dt_27_85_half, 1),
        },
        "recommendation": (
            "区分「持续热稳态电流（按固件软件功率上限或 12–15 A 计）」与「短时峰值电流（27 A / 32 A）」两档口径："
            f"若持续高载超 15 A，{pr_12v_peak_no_hands:.0f} A 下电池自身 I²R 暴增至 {i2r_27:.1f} W"
            f"（半堵风温 {25.0 + dt_27_90_half:.1f}–{25.0 + dt_27_85_half:.1f} °C，远超 PETG Tg 70–80 °C 与 18650 60 °C 上限），"
            "必须将后背 4010/5010 排气风扇从预留改为标配，并在核心板固件写入总电流限流/降额策略。"
        ),
    }


def audit_conflict_4_continuous_150g() -> dict:
    """4. 'Continuous <= 150 g' claim vs actual 5-pose torque ratios and safety.py 1.5x/5s retract rule."""
    calc_md_path = CALC_DIR / "calc-report.md"
    hw_readme_path = REPO_ROOT / "hardware/humanoid-a/README.md"
    safety_path = SW_ROOT / "rwc_h1a/safety.py"

    cm_ln, _, _ = _find_line(calc_md_path, r"持续作业负载控制在\s*≤\s*150\s*g")
    rm_ln, _, _ = _find_line(hw_readme_path, r"持续负载\s*≤\s*150\s*g")
    sf_pct_ln, _, _ = _find_line(safety_path, r'"overload_pct":\s*([0-9.]+)')
    sf_s_ln, _, _ = _find_line(safety_path, r'"overload_s":\s*([0-9.]+)')

    ctx = arm_tradeoff.load_context()
    base_150 = arm_tradeoff._eval_pose_torques(ctx, s1_servo="STS3250", s3_servo="ST3215", spring_nm=0.0)["150g"]
    # Also compute maximum continuous payload that clears 1.5x across all 5 working poses on baseline
    # Solve analytically for each working pose on baseline
    dyn = ctx["arm_dyn"]
    s1_lim = ctx["overload_ratio"] * ctx["rated_nm"]["STS3250"]
    s3_lim = ctx["overload_ratio"] * ctx["rated_nm"]["ST3215"]
    max_ok_g = 9999.0
    for pname in arm_tradeoff.WORKING_POSES:
        q = rwc_kin.POSES[pname]
        a1, a2, a3 = q[0] * arm_tradeoff.DEG, q[1] * arm_tradeoff.DEG, q[2] * arm_tradeoff.DEG
        ch = rwc_kin.arm_chain(q, "right", ctx["tcp_hard_mm"])
        dy_s = (ch["tcp"][1] - ch["shoulder"][1]) * 1e-3
        dy_e = (ch["tcp"][1] - ch["elbow"][1]) * 1e-3
        t1_0 = (dyn["M1_kgm"] * math.sin(a1) + dyn["M2_kgm"] * math.sin(a1 + a3)) * math.cos(a2) * arm_tradeoff.G
        t3_0 = dyn["M2_kgm"] * math.sin(a1 + a3) * math.cos(a2) * arm_tradeoff.G
        if dy_s > 1e-6:
            max_ok_g = min(max_ok_g, max(0.0, (s1_lim - abs(t1_0)) / (dy_s * arm_tradeoff.G) * 1e3))
        if dy_e > 1e-6:
            max_ok_g = min(max_ok_g, max(0.0, (s3_lim - abs(t3_0)) / (dy_e * arm_tradeoff.G) * 1e3))

    aligned = base_150["working_breach_count"] == 0
    return {
        "id": "C4_continuous_150g_claim",
        "status_001_item": 4,
        "title": "「持续作业 ≤ 150 g」口径 vs 5 个常用作业姿态实算力矩与 1.5x / 5 s 收臂规则",
        "status": "RESOLVED" if aligned else "OPEN",
        "citations": [
            {"side": "calc_report_s6_1", "ref": f"{_rel(calc_md_path)}:{cm_ln}", "claim": "持续作业负载 ≤ 150 g"},
            {"side": "hardware_readme", "ref": f"{_rel(hw_readme_path)}:{rm_ln}", "claim": "持续负载 ≤ 150 g"},
            {"side": "safety_overload_pct", "ref": f"{_rel(safety_path)}:{sf_pct_ln}",
             "value_pct": rwc_safety.AGENT["overload_pct"]},
            {"side": "safety_overload_s", "ref": f"{_rel(safety_path)}:{sf_s_ln}",
             "value_s": rwc_safety.AGENT["overload_s"]},
        ],
        "delta": {
            "baseline_150g_working_max_s1_x": base_150["working_max_s1_x"],
            "baseline_150g_working_max_s3_x": base_150["working_max_s3_x"],
            "baseline_150g_breach_count": base_150["working_breach_count"],
            "baseline_150g_breach_poses": base_150["working_breach_poses"],
            "baseline_true_continuous_payload_under_1p5x_g": round(max_ok_g, 1),
            "by_pose_150g": {
                p: {"s1_x": base_150["poses"][p]["s1_rated_x"], "s3_x": base_150["poses"][p]["s3_rated_x"]}
                for p in arm_tradeoff.ALL_EVAL_POSES
            },
        },
        "recommendation": (
            f"二选一立即对齐：① 不改硬件时将手册持续负载口径下调至 ≤ {int(max_ok_g // 10 * 10)} g"
            f"（基线全 5 作业姿态不触发 1.5x/5 s 收臂的真实上限仅约 {max_ok_g:.0f} g，150 g/300 g 仅限 ≤ 5 s 短时抓取）；"
            "② 若保留「持续 150 g」承诺，则须同步采用 arm_tradeoff.py 的 A1+A2 组合（0.8 N·m 肩弹簧 + 双肘 STS3250，"
            "全 5 作业姿态 150 g 峰值降至 ≤ 1.25x，0 姿态触发收臂）。"
        ),
    }


def audit_all() -> dict:
    status_doc = REPO_ROOT / "hardware/humanoid-a/docs/RWC-H1A-STATUS-001_模块成熟度与待设计清单.md"
    s0_ln, _, _ = _find_line(status_doc, r"^## 要先定下来的四件事")
    item_lines = {}
    for num in (1, 2, 3, 4):
        ln, txt, _ = _find_line(status_doc, rf"^{num}\.\s+")
        item_lines[num] = {"ref": f"{_rel(status_doc)}:{ln}", "text": txt}

    conflicts = [
        audit_conflict_1_shoulder_range(),
        audit_conflict_2_stylus_grounding(),
        audit_conflict_3_thermal_current(),
        audit_conflict_4_continuous_150g(),
    ]
    for c in conflicts:
        c["status_001_ref"] = item_lines[c["status_001_item"]]

    open_ids = [c["id"] for c in conflicts if c["status"] == "OPEN"]
    return {
        "source_index": f"{_rel(status_doc)}:{s0_ln}",
        "total_conflicts_tracked": len(conflicts),
        "open_count": len(open_ids),
        "resolved_count": len(conflicts) - len(open_ids),
        "open_ids": open_ids,
        "conflicts": conflicts,
    }


def _print_report(report: dict) -> None:
    print(f"RWC-H1A STATUS-001 四项跨文档冲突实时核查（索引：{report['source_index']}）")
    print(f"总计：{report['total_conflicts_tracked']} 项 | 未决 OPEN：{report['open_count']} 项 | 已闭合：{report['resolved_count']} 项\n")
    for c in report["conflicts"]:
        print(f"[{c['status']}] #{c['status_001_item']} {c['title']}")
        print(f"  STATUS-001: {c['status_001_ref']['ref']}")
        for cit in c["citations"]:
            extra = {k: v for k, v in cit.items() if k not in ("side", "ref")}
            print(f"  - {cit['side']}: {cit['ref']} -> {extra}")
        print(f"  差异：{c['delta']}")
        print(f"  建议：{c['recommendation']}\n")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Audit the 4 open cross-doc conflicts in RWC-H1A-STATUS-001.")
    ap.add_argument("--report", action="store_true", help="Print human-readable audit report (default).")
    ap.add_argument("--json", action="store_true", help="Emit machine-readable JSON audit report.")
    ap.add_argument("--check", action="store_true", help="Verify all 4 live parsers locate valid file:line citations.")
    ap.add_argument("--fail-on-open", action="store_true", help="Exit 1 if any tracked conflict remains OPEN.")
    args = ap.parse_args(argv)

    report = audit_all()

    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        _print_report(report)
        if args.check:
            print(f"parser-check: PASS ({report['total_conflicts_tracked']}/4 conflicts parsed with live file:line citations; "
                  f"open={report['open_count']})")

    if args.fail_on_open and report["open_count"] > 0:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
