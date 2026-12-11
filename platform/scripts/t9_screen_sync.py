#!/usr/bin/env python
"""T9 同步实测：屏幕时钟法，重复测几次，汇总成记录表。

    # 真机（相机对着屏幕，浏览器全屏打开脚本打印的地址）
    python scripts/t9_screen_sync.py --config so101.json --repeats 5 --out t9/
    # 没有硬件时用模拟相机演练一遍流程
    python scripts/t9_screen_sync.py --sim --repeats 3 --out /tmp/t9-sim

每次测量都是 `measure-sync` 同一套（屏幕毫秒时钟，两路相机都拍到整个靶标）。屏幕自己的显示延迟测不出来，
结果里的不确定度写的是假设的上界（默认 35 ms），**不能当作绝对的同步误差**；多次重复用来看稳定性。
重复之间重启相机取流（`fresh_cameras`），不重启屏幕页面。判定线取质检里的同步阈值（警告 5 ms、不合格 10 ms，
同一份 `ArmQCConfig`）。输出：`t9_sync_report.json`（每次的原始结果加汇总）、`t9_sync_record.md`（可直接贴进记录的表）。
**真机部分未实测。**
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path
from typing import Callable

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from api.collection.arm_qc import ArmQCConfig  # noqa: E402


def summarize(results: list[dict], cfg: ArmQCConfig | None = None) -> dict:
    cfg = cfg or ArmQCConfig()
    usable = [r for r in results if r.get("usable")]
    cams = sorted({c for r in usable for c in r["cameras"]})
    per_cam = {}
    for c in cams:
        offs = [r["cameras"][c]["offset_ms"] for r in usable if c in r["cameras"]]
        per_cam[c] = {
            "n": len(offs),
            "mean_ms": round(statistics.fmean(offs), 3),
            "stdev_ms": round(statistics.pstdev(offs), 3) if len(offs) > 1 else 0.0,
            "min_ms": round(min(offs), 3),
            "max_ms": round(max(offs), 3),
            "verdict": (
                "fail"
                if abs(statistics.fmean(offs)) > cfg.sync_fail_ms
                else "warn"
                if abs(statistics.fmean(offs)) > cfg.sync_warn_ms
                else "pass"
            ),
        }
    inter = [r["inter_camera_ms"] for r in usable if r.get("inter_camera_ms") is not None]
    return {
        "repeats": len(results),
        "usable": len(usable),
        "cameras": per_cam,
        "inter_camera_ms": {"mean": round(statistics.fmean(inter), 3), "max_abs": round(max(abs(x) for x in inter), 3)}
        if inter
        else None,
        "thresholds_ms": {
            "warn": cfg.sync_warn_ms,
            "fail": cfg.sync_fail_ms,
            "inter_camera_fail": cfg.sync_inter_camera_fail_ms,
        },
        "uncertainty_ms": usable[0].get("uncertainty_ms") if usable else None,
        "note": "屏幕自己的显示延迟测不出来；不确定度是假设的上界，不是实测。",
    }


def run_repeats(measure: Callable[[], dict], repeats: int) -> list[dict]:
    return [measure() for _ in range(repeats)]


def render_record(summary: dict, *, source: str) -> str:
    out = [
        f"# T9 同步实测记录（屏幕时钟法）— {source}",
        "",
        f"重复 {summary['repeats']} 次，可用 {summary['usable']} 次。"
        f"判定线：警告 {summary['thresholds_ms']['warn']} ms，不合格 {summary['thresholds_ms']['fail']} ms。",
        "",
        "| 相机 | 次数 | 平均 ms | 标准差 ms | 最小 | 最大 | 判定 |",
        "|---|---|---|---|---|---|---|",
    ]
    for c, v in summary["cameras"].items():
        out.append(
            f"| {c} | {v['n']} | {v['mean_ms']} | {v['stdev_ms']} | {v['min_ms']} | {v['max_ms']} | {v['verdict']} |"
        )
    ic = summary["inter_camera_ms"]
    out += [
        "",
        "两路相机之间：" + ("—" if ic is None else "平均 %s ms，最大绝对值 %s ms" % (ic["mean"], ic["max_abs"])),
        f"不确定度（假设上界）：{summary['uncertainty_ms']}",
        "",
        f"说明：{summary['note']}",
        "",
        "记录栏：摆放（相机到屏幕距离、屏幕刷新率）____；曝光设定 ____；环境光 ____；结论 ____",
        "",
    ]
    return "\n".join(out)


def _sim_measure() -> Callable[[], dict]:
    from rig.recorder import utc_now_iso
    from rig.session import build_sim_rig
    from rig.sync_probe import measure_sync

    rig = build_sim_rig()
    return lambda: measure_sync(rig.fresh_cameras(), rig.clock, duration_s=4.0, wall_time=utc_now_iso)


def _real_measure(config_path: str, bound_ms: float) -> Callable[[], dict]:  # pragma: no cover - 需要真机
    from rig.config import load_config
    from rig.screen_display import ScreenClockServer
    from rig.session import Rig

    rig = Rig(load_config(config_path))
    server = ScreenClockServer(rig.clock)
    server.start()
    print(f"在相机对着的那块屏幕上，用浏览器全屏打开：{server.url}")
    if not server.wait_for_page(120):
        raise SystemExit("等了 120 秒页面没有连上")
    return lambda: rig.measure_sync(server, duration_s=4.0, display_latency_bound_ms=bound_ms)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config")
    ap.add_argument("--sim", action="store_true")
    ap.add_argument("--repeats", type=int, default=5)
    ap.add_argument("--display-latency-bound-ms", type=float, default=35.0)
    ap.add_argument("--out", required=True)
    args = ap.parse_args(argv)
    if not args.sim and not args.config:
        ap.error("真机需要 --config；没有硬件用 --sim 演练")
    measure = _sim_measure() if args.sim else _real_measure(args.config, args.display_latency_bound_ms)
    results = run_repeats(measure, args.repeats)
    summary = summarize(results)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    source = "模拟演练（不是实测）" if args.sim else "真机"
    (out / "t9_sync_report.json").write_text(
        json.dumps({"source": source, "summary": summary, "runs": results}, indent=1, ensure_ascii=False),
        encoding="utf-8",
    )
    (out / "t9_sync_record.md").write_text(render_record(summary, source=source), encoding="utf-8")
    print((out / "t9_sync_record.md").read_text(encoding="utf-8"))
    return (
        0
        if summary["usable"] == summary["repeats"] and all(v["verdict"] != "fail" for v in summary["cameras"].values())
        else 1
    )


if __name__ == "__main__":
    sys.exit(main())
