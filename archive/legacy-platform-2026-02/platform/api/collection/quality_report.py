"""批次质量报告：随每次导出生成，说明这批数据是怎么筛出来的、质量指标的分布，以及已知局限。"""

from __future__ import annotations

import json
from collections import Counter
from typing import Any, Optional

import numpy as np


def _check(report: dict, check_id: str) -> dict:
    for c in report.get("checks", []):
        if c.get("id") == check_id:
            return c
    return {}


def _distribution(values: list[float]) -> Optional[dict]:
    clean = [v for v in values if v is not None]
    if not clean:
        return None
    arr = np.asarray(clean, dtype=np.float64)
    return {"n": int(arr.size), "min": round(float(arr.min()), 4), "median": round(float(np.median(arr)), 4),
            "p95": round(float(np.quantile(arr, 0.95)), 4), "max": round(float(arr.max()), 4)}


def build_quality_report(*, task: dict, all_episodes: list[dict], included: list[dict], export_summary: dict,
                         export_id: str, buyer_ref: str, generated_at: str, already_delivered: int) -> dict:
    """`all_episodes` 是该任务下所有已定稿的采集包（含被拒收的），`included` 是本批导出的。"""
    status_counts = Counter(e["status"] for e in all_episodes)
    reject_reasons: Counter = Counter()
    duplicate_rejections = 0
    rejected_rows: list[dict] = []
    for e in all_episodes:
        if e["status"] != "rejected":
            continue
        qc_report = e.get("qc_report") or {}
        failed = qc_report.get("failed_checks") or ["manual_review"]
        reject_reasons.update(failed)
        duplicate_rejections += int("duplicate" in failed)
        rejected_rows.append({
            "episode_id": e["episode_id"], "failed_checks": failed,
            "reasons": [c.get("message") for c in qc_report.get("checks", []) if c.get("status") == "fail"]
            or [e.get("review_note")],
        })

    metrics: dict[str, list] = {k: [] for k in (
        "duration_s", "clock_alignment_error_ms", "sync_method_disagreement_ms", "sync_fit_residual_ms_rms",
        "tracking_lost_ratio", "pose_max_jump_mm")}
    device_metrics: dict[str, list] = {}
    rates: dict[str, list] = {}
    drops: dict[str, list] = {}
    rows: list[dict] = []
    manual_passes = 0
    rules_versions: Counter = Counter()
    thresholds: Any = None
    for e in included:
        report = e.get("qc_report") or {}
        manifest = e.get("manifest") or {}
        rules_versions[report.get("rules_version")] += 1
        thresholds = thresholds or report.get("thresholds")
        manual_passes += int(report.get("verdict") != "passed")
        sync = _check(report, "sync").get("measured", {})
        lag = _check(report, "clock_alignment").get("measured", {})
        for key, value in _check(report, "device_quality").get("measured", {}).items():
            device_metrics.setdefault(key, []).append(value)
        tracking = _check(report, "tracking").get("measured", {})
        rate_measured = _check(report, "rates").get("measured", {})
        metrics["duration_s"].append(e.get("valid_duration_s"))
        metrics["clock_alignment_error_ms"].append(lag.get("error_ms"))
        metrics["sync_method_disagreement_ms"].append(sync.get("disagreement_ms"))
        metrics["sync_fit_residual_ms_rms"].append(sync.get("residual_ms_rms"))
        metrics["tracking_lost_ratio"].append(tracking.get("tracking_lost_ratio"))
        metrics["pose_max_jump_mm"].append(tracking.get("pose_max_jump_mm"))
        for stream, m in rate_measured.items():
            rates.setdefault(stream, []).append(m.get("rate_hz"))
            drops.setdefault(stream, []).append(m.get("drop_ratio"))
        rows.append({
            "episode_id": e["episode_id"], "valid_duration_s": e.get("valid_duration_s"),
            "verdict": report.get("verdict"), "manually_reviewed": bool(e.get("reviewed_by")),
            "clock_alignment_error_ms": lag.get("error_ms"),
            "sync_method_disagreement_ms": sync.get("disagreement_ms"),
            "tracking_lost_ratio": tracking.get("tracking_lost_ratio"),
            "device_model": manifest.get("device_model"), "firmware_version": manifest.get("firmware_version"),
            "calibration_id": manifest.get("calibration_id"), "operator_id": manifest.get("operator_id"),
            "package_fingerprint": e.get("package_fingerprint"), "qc_report_digest": e.get("qc_report_digest"),
        })

    def breakdown(key: str) -> dict:
        return dict(Counter((e.get("manifest") or {}).get(key) or "unknown" for e in included))

    finalized = sum(status_counts.values())
    return {
        "report_version": "rwc-quality-report/0.1",
        "export_id": export_id,
        "generated_at": generated_at,
        "buyer_ref": buyer_ref,
        "task": {"id": task["id"], "title": task["title"], "instruction": task["instruction"],
                 "scene_type": task["scene_type"]},
        "format": "lerobot_v3",
        "dataset": {
            "episodes": export_summary["total_episodes"], "frames": export_summary["total_frames"],
            "fps": export_summary["fps"], "hours": round(export_summary["total_duration_s"] / 3600, 4),
        },
        "funnel": {
            "submitted": finalized,
            "by_status": dict(status_counts),
            "pass_rate": round(status_counts.get("passed", 0) / finalized, 4) if finalized else None,
            "reject_reasons": dict(reject_reasons),
            "rejected_as_duplicate": duplicate_rejections,
            "passed_but_already_delivered_to_this_buyer": already_delivered,
            "included_after_manual_review": manual_passes,
        },
        "metrics": {
            **{name: _distribution(values) for name, values in metrics.items()},
            "rate_hz": {s: _distribution(v) for s, v in rates.items()},
            "drop_ratio": {s: _distribution(v) for s, v in drops.items()},
            "device_reported": {k: _distribution(v) for k, v in device_metrics.items()},
        },
        "breakdown": {
            "device_model": breakdown("device_model"), "firmware_version": breakdown("firmware_version"),
            "calibration_id": breakdown("calibration_id"), "operator_id": breakdown("operator_id"),
            "scene_type": breakdown("scene_type"),
        },
        "qc": {"rules_versions": dict(rules_versions), "thresholds": thresholds},
        "limitations": [
            "clock_alignment_error_ms 是服务端用角速度互相关重新估计的“手机侧数据与传感板数据”错位；"
            "运动不足的采集包该项为空（未评估）。",
            "相机画面与传感板之间的直接对时（同步灯）目前只采信采集端的估计并检查三种方法是否互相一致，"
            "服务端尚未解码视频复核。",
            "metrics.device_reported 是采集端 quality.json 自报的指标，平台未复算。",
            "重复检测覆盖：整包相同、单个数据文件相同、位姿与开合轨迹相同；不覆盖叠加噪声后的重复。",
            "视频未经解码检查（清晰度、曝光、遮挡不在自动质检范围内）。",
        ],
        "episodes": rows,
        "rejected_episodes": rejected_rows,
    }


def render_markdown(report: dict) -> str:
    d, f, m = report["dataset"], report["funnel"], report["metrics"]

    def dist(x: Optional[dict], unit: str = "") -> str:
        if not x:
            return "未评估"
        return f"中位数 {x['median']}{unit}，95 分位 {x['p95']}{unit}，最大 {x['max']}{unit}（n={x['n']}）"

    lines = [
        f"# 数据批次质量报告 {report['export_id']}",
        "",
        f"- 任务：{report['task']['title']}（{report['task']['id']}），场景 {report['task']['scene_type']}",
        f"- 生成时间：{report['generated_at']}",
        f"- 格式：LeRobot v3.0；{d['episodes']} 个采集包，{d['frames']} 帧，{d['fps']} fps，合计 {d['hours']} 小时",
        "",
        "## 筛选过程",
        "",
        f"- 该任务累计提交 {f['submitted']} 个采集包；各状态数量：{json.dumps(f['by_status'], ensure_ascii=False)}",
        f"- 通过率：{f['pass_rate']}",
        f"- 拒收原因（按质检项计数）：{json.dumps(f['reject_reasons'], ensure_ascii=False)}",
        f"- 因重复被拒收：{f['rejected_as_duplicate']} 个",
        f"- 已通过、但此前已交付给同一对象而未重复纳入：{f['passed_but_already_delivered_to_this_buyer']} 个",
        f"- 本批中经人工复核后纳入：{f['included_after_manual_review']} 个",
        "",
        "## 质量指标（本批纳入的采集包）",
        "",
        f"- 时长：{dist(m['duration_s'], ' s')}",
        f"- 手机侧数据与传感板数据的错位（服务端复核）：{dist(m['clock_alignment_error_ms'], ' ms')}",
        f"- 采集端三种对时方法之间的最大分歧：{dist(m['sync_method_disagreement_ms'], ' ms')}",
        f"- 时钟拟合残差（均方根）：{dist(m['sync_fit_residual_ms_rms'], ' ms')}",
        f"- 位姿跟踪丢失占比：{dist(m['tracking_lost_ratio'])}",
        f"- 相邻帧位置跳变最大值：{dist(m['pose_max_jump_mm'], ' mm')}",
    ]
    for key, x in m["device_reported"].items():
        lines.append(f"- 采集端自报 {key}：{dist(x)}")
    for stream, x in m["rate_hz"].items():
        lines.append(f"- {stream} 实测频率：{dist(x, ' Hz')}；丢样占比：{dist(m['drop_ratio'].get(stream))}")
    lines += ["", "## 构成", ""]
    for key, counts in report["breakdown"].items():
        lines.append(f"- {key}：{json.dumps(counts, ensure_ascii=False)}")
    lines += ["", "## 质检规则", "",
              f"- 规则版本：{json.dumps(report['qc']['rules_versions'], ensure_ascii=False)}",
              f"- 阈值：`{json.dumps(report['qc']['thresholds'], ensure_ascii=False)}`",
              "", "## 已知局限", ""]
    lines += [f"- {text}" for text in report["limitations"]]
    lines += ["", "## 采集包清单", "", "| episode_id | 有效时长 s | 时钟错位 ms | 对时分歧 ms | 设备 | 固件 | 标定 |",
              "|---|---|---|---|---|---|---|"]
    for r in report["episodes"]:
        lines.append(f"| {r['episode_id']} | {r['valid_duration_s']} | {r['clock_alignment_error_ms']} "
                     f"| {r['sync_method_disagreement_ms']} | {r['device_model']} | {r['firmware_version']} "
                     f"| {r['calibration_id']} |")
    lines += ["", "## 不合格采集包与原因", ""]
    for r in report["rejected_episodes"]:
        lines.append(f"- {r['episode_id']}：{'；'.join(str(x) for x in r['reasons'] if x)}")
    return "\n".join(lines) + "\n"
