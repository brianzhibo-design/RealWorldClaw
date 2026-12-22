"""底盘抬升安全点动自检（`rwc base-test`），仅使用 Python 标准库。

使用前必须将 4 只全向轮放在 M1 抬升维护支架上并离开桌面/地面至少 20 mm，
再显式传入 `--wheels-lifted`。支持 `--dry-run` 离线预览与速度/时长边界钳位；
真实联机执行时在 `finally` 中始终下发 `stop_all`（`api.stop()`）。装了感知系统的，先进检修模式，结束时关掉。
"""
from __future__ import annotations

import math
import sys

SPEED_MIN_M_S = 0.01
SPEED_MAX_M_S = 0.05
SPEED_DEFAULT_M_S = 0.03

YAW_MIN_RAD_S = 0.05
YAW_MAX_RAD_S = 0.20
YAW_DEFAULT_RAD_S = 0.10

STEP_MIN_S = 0.1
STEP_MAX_S = 1.0
STEP_DEFAULT_S = 0.3

# move_base 工具 schema 的 speed_mm_s 最小值为 20 mm/s（见 rwc_h1a/robot.py）
MOVE_BASE_MIN_SPEED_MM_S = 20.0
BENCH_S = 60                         # 检修模式开多久：六步加等待用不到 30 s

LIFT_ERROR_MSG = (
    "安全拒绝：未传入 --wheels-lifted，已中止底盘点动测试（未连接机器人）。\n"
    "请先将机器人放置到 M1 抬升维护支架上，确认 4 只全向轮均悬空 ≥ 20 mm，"
    "周边无人员与线缆缠绕后，再重新执行并加上 --wheels-lifted。"
)


def _clamp_finite(name: str, value: float, lo: float, hi: float) -> tuple[float, bool]:
    v = float(value)
    if not math.isfinite(v):
        raise ValueError(f"参数 {name} 必须是有限数值，收到 {value!r}")
    if v < lo:
        return lo, True
    if v > hi:
        return hi, True
    return v, False


def build_base_test_plan(
    speed: float = SPEED_DEFAULT_M_S,
    yaw: float = YAW_DEFAULT_RAD_S,
    step_s: float = STEP_DEFAULT_S,
) -> dict:
    """按安全边界钳位参数，生成 +x / -x / +y / -y / +yaw / -yaw 六步点动计划。

    坐标系遵循 RWC-H1A-API-001 机器人系（x 向右、y 向前、+yaw 逆时针）：
    `move_base` 接收 `forward_mm`（+y）、`left_mm`（-x）、`turn_deg`（+yaw）。
    """
    sp, sp_clamped = _clamp_finite("speed", speed, SPEED_MIN_M_S, SPEED_MAX_M_S)
    yw, yw_clamped = _clamp_finite("yaw", yaw, YAW_MIN_RAD_S, YAW_MAX_RAD_S)
    dt, dt_clamped = _clamp_finite("step_s", step_s, STEP_MIN_S, STEP_MAX_S)

    clamped: list[str] = []
    if sp_clamped:
        clamped.append(f"speed 已钳位到 {sp:.3f} m/s（允许 {SPEED_MIN_M_S:.2f}..{SPEED_MAX_M_S:.2f} m/s）")
    if yw_clamped:
        clamped.append(f"yaw 已钳位到 {yw:.3f} rad/s（允许 {YAW_MIN_RAD_S:.2f}..{YAW_MAX_RAD_S:.2f} rad/s）")
    if dt_clamped:
        clamped.append(f"step_s 已钳位到 {dt:.2f} s（允许 {STEP_MIN_S:.1f}..{STEP_MAX_S:.1f} s）")

    dist_mm = round(sp * 1000.0 * dt, 2)
    turn_deg = round(math.degrees(yw) * dt, 2)
    req_speed_mm_s = round(sp * 1000.0, 2)
    cmd_speed_mm_s = max(MOVE_BASE_MIN_SPEED_MM_S, req_speed_mm_s)
    notes: list[str] = []
    if req_speed_mm_s < MOVE_BASE_MIN_SPEED_MM_S:
        notes.append(
            f"move_base 的 speed_mm_s 下限为 {MOVE_BASE_MIN_SPEED_MM_S:.0f} mm/s，"
            f"下发速度参数取 {cmd_speed_mm_s:.0f} mm/s，单步位移仍按 {req_speed_mm_s:g} mm/s × {dt:g} s = {dist_mm:g} mm 计算。"
        )
    notes.append("旋转步幅由 yaw × step_s 计算为 turn_deg；底层角速度沿用服务端默认 base_yaw_rate。")

    steps = [
        {"label": "+x", "desc": "向右平移",
         "args": {"forward_mm": 0.0, "left_mm": -dist_mm, "turn_deg": 0.0, "speed_mm_s": cmd_speed_mm_s}},
        {"label": "-x", "desc": "向左平移",
         "args": {"forward_mm": 0.0, "left_mm": dist_mm, "turn_deg": 0.0, "speed_mm_s": cmd_speed_mm_s}},
        {"label": "+y", "desc": "向前平移",
         "args": {"forward_mm": dist_mm, "left_mm": 0.0, "turn_deg": 0.0, "speed_mm_s": cmd_speed_mm_s}},
        {"label": "-y", "desc": "向后平移",
         "args": {"forward_mm": -dist_mm, "left_mm": 0.0, "turn_deg": 0.0, "speed_mm_s": cmd_speed_mm_s}},
        {"label": "+yaw", "desc": "原地左转（CCW）",
         "args": {"forward_mm": 0.0, "left_mm": 0.0, "turn_deg": turn_deg, "speed_mm_s": cmd_speed_mm_s}},
        {"label": "-yaw", "desc": "原地右转（CW）",
         "args": {"forward_mm": 0.0, "left_mm": 0.0, "turn_deg": -turn_deg, "speed_mm_s": cmd_speed_mm_s}},
    ]
    return {
        "speed_m_s": sp,
        "yaw_rad_s": yw,
        "step_s": dt,
        "cmd_speed_mm_s": cmd_speed_mm_s,
        "dist_mm": dist_mm,
        "turn_deg": turn_deg,
        "clamped": clamped,
        "notes": notes,
        "steps": steps,
    }


def format_base_test_plan(plan: dict, *, dry_run: bool = False) -> str:
    mode = "干跑预览（dry-run，不连接机器人）" if dry_run else "联机抬升点动"
    lines = [
        f"RWC-H1A 底盘抬升安全点动（base-test，{mode}）",
        f"  线速度: {plan['speed_m_s']:.3f} m/s | 角速度: {plan['yaw_rad_s']:.3f} rad/s | "
        f"单步时长: {plan['step_s']:.2f} s | 位移: {plan['dist_mm']:g} mm | 转角: {plan['turn_deg']:g}°",
    ]
    for msg in plan["clamped"]:
        lines.append(f"  [提示] {msg}")
    for msg in plan["notes"]:
        lines.append(f"  [说明] {msg}")
    for idx, step in enumerate(plan["steps"], 1):
        a = step["args"]
        lines.append(
            f"  {idx}. {step['label']:<4}（{step['desc']}） -> move_base "
            f"forward_mm={a['forward_mm']:g} left_mm={a['left_mm']:g} "
            f"turn_deg={a['turn_deg']:g} speed_mm_s={a['speed_mm_s']:g}"
        )
    lines.append("  结束保护: finally 始终调用 stop_all（POST /v1/stop）")
    return "\n".join(lines)


def run_cli(args, api_factory=None, *, stdout=None, stderr=None) -> int:
    out = sys.stdout if stdout is None else stdout
    err = sys.stderr if stderr is None else stderr
    if not getattr(args, "wheels_lifted", False):
        print(LIFT_ERROR_MSG, file=err)
        return 2
    try:
        plan = build_base_test_plan(speed=args.speed, yaw=args.yaw, step_s=args.step_s)
    except ValueError as exc:
        print(f"参数错误：{exc}", file=err)
        return 2
    dry_run = bool(getattr(args, "dry_run", False))
    print(format_base_test_plan(plan, dry_run=dry_run), file=out, flush=True)
    if dry_run:
        return 0
    if api_factory is None:
        from .client import api_for
        api_factory = lambda: api_for(getattr(args, "robot", None))[0]  # noqa: E731
    api = api_factory()
    exc_seen: BaseException | None = None
    # 架起来以后，边沿传感器会说“没有地面”，不许开车：先开检修模式。没装感知系统的不用
    sensing = ((api.status() or {}).get("base") or {}).get("sensing", "none")
    bench = sensing != "none"
    if bench:
        print("请在 10 秒内按一下机器人背部的确认键：进入检修模式（感知系统不参与，限速 60 mm/s）……", file=err, flush=True)
        try:
            api.bench(BENCH_S)
        except Exception as e:
            print(f"没有进入检修模式：{e}\n要 operator 角色，而且有人在 10 秒内按确认键。", file=err)
            return 3
    try:
        for idx, step in enumerate(plan["steps"], 1):
            print(f"[{idx}/{len(plan['steps'])}] 执行 {step['label']}（{step['desc']}）…", file=out, flush=True)
            api.call("move_base", dict(step["args"]))
    except BaseException as exc:
        exc_seen = exc
        raise
    finally:
        try:
            api.stop()
        except Exception as stop_err:
            print(f"警告：结束时下发 stop_all 失败：{stop_err}", file=err)
            if exc_seen is None:
                raise
        finally:
            if bench:
                try:
                    api.bench(0)
                except Exception as e:
                    print(f"警告：检修模式没关掉（{e}），{BENCH_S} 秒后自己关", file=err)
    print("完成：6 步抬升点动结束，已下发 stop_all。", file=out, flush=True)
    return 0


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(prog="rwc base-test", description="底盘抬升安全点动自检（须先架在 M1 支架上）")
    ap.add_argument("--wheels-lifted", action="store_true", help="确认 4 只全向轮已离开支撑面 ≥ 20 mm（必填）")
    ap.add_argument("--dry-run", action="store_true", help="仅打印计划点动序列，不连接机器人")
    ap.add_argument("--speed", type=float, default=SPEED_DEFAULT_M_S, help="线速度 m/s（钳位 0.01..0.05，默认 0.03）")
    ap.add_argument("--yaw", type=float, default=YAW_DEFAULT_RAD_S, help="角速度 rad/s（钳位 0.05..0.20，默认 0.10）")
    ap.add_argument("--step-s", type=float, default=STEP_DEFAULT_S, help="单步时长 s（钳位 0.1..1.0，默认 0.3）")
    ap.add_argument("--robot", default=None, help="用哪台（robots.json 里的名字）")
    return run_cli(ap.parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())
