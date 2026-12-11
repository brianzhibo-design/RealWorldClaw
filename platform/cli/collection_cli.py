#!/usr/bin/env python3
"""数据采集命令行：校验、上传、合成采集包。

    python -m cli.collection_cli validate <采集包目录>
    python -m cli.collection_cli upload <采集包目录> --assignment <领取编号> --api-url http://localhost:8000/api/v1
    python -m cli.collection_cli synth <输出目录> --episode-id ep-001 --task-id <任务编号> --device-id <序列号> \
        --operator-id <采集员假名>

也可以经主命令调用：`rwc collect validate ...`。

登录令牌从环境变量 RWC_TOKEN 读取（不接受命令行参数，避免留在 shell 历史里）。
"""

from __future__ import annotations

import argparse
import json
import os
import sys


def add_collect_arguments(parser: argparse.ArgumentParser) -> None:
    sub = parser.add_subparsers(dest="collect_cmd")

    validate = sub.add_parser("validate", help="离线校验一个采集包（清单、校验和、质检预检）")
    validate.add_argument("path")
    validate.add_argument("--json", action="store_true", help="输出 JSON")

    upload = sub.add_parser("upload", help="校验并上传一个采集包")
    upload.add_argument("path")
    upload.add_argument("--assignment", required=True, help="领取任务后得到的 assignment id")
    upload.add_argument("--api-url", default=os.environ.get("RWC_API_URL", "http://localhost:8000/api/v1"))
    upload.add_argument("--skip-validate", action="store_true", help="跳过本地校验，直接上传")

    synth = sub.add_parser("synth", help="生成一个合成采集包（联调与测试用）")
    synth.add_argument("out")
    synth.add_argument("--episode-id", required=True)
    synth.add_argument("--task-id", required=True)
    synth.add_argument("--device-id", required=True)
    synth.add_argument("--operator-id", required=True)
    synth.add_argument("--scene-type", default="kitchen")
    synth.add_argument("--calibration-id", default="c0ffee000001")
    synth.add_argument("--duration", type=float, default=20.0)
    synth.add_argument("--seed", type=int, default=0)
    synth.add_argument("--drop-video-frames", type=float, default=0.0, help="丢帧比例，例如 0.05")
    synth.add_argument("--shuffle-timestamps", choices=["imu"], default=None, help="让某一路时间戳乱序")
    synth.add_argument("--sync-offset-ms", type=float, default=0.0,
                       help="传感板数据整体相对视频 / 位姿错开的毫秒数")
    synth.add_argument("--copy-of", default=None, help="不生成新数据，而是把已有采集包换个 episode_id 重新打包")


def _print_validation(result: dict) -> None:
    for error in result["errors"]:
        print(f"✗ {error}")
    for issue in result["format_issues"]:
        print(f"✗ [{issue['code']}] {issue['message']}")
    preview = result.get("qc_preview")
    if preview:
        print(f"质检预检：{preview['verdict']}（实测时长 {preview['measured_duration_s']} s）")
        for check_id, message in preview["messages"].items():
            print(f"  - {check_id}: {message}")
        print("提示：预检不含查重和归属核对，最终结果以服务端为准。")
    if result["ok"]:
        print("✓ 采集包格式完整，校验和一致")


def run_collect(args: argparse.Namespace) -> int:
    if args.collect_cmd == "validate":
        from api.collection.uploader import validate_package
        result = validate_package(args.path)
        if args.json:
            print(json.dumps(result, ensure_ascii=False, indent=2))
        else:
            _print_validation(result)
        rejected = (result.get("qc_preview") or {}).get("verdict") == "rejected"
        return 0 if result["ok"] and not rejected else 1

    if args.collect_cmd == "upload":
        import httpx

        from api.collection.uploader import UploadError, upload_package, validate_package
        token = os.environ.get("RWC_TOKEN")
        if not token:
            print("请先设置环境变量 RWC_TOKEN（登录后得到的 access token）", file=sys.stderr)
            return 2
        if not args.skip_validate:
            result = validate_package(args.path)
            _print_validation(result)
            if not result["ok"]:
                print("本地校验未通过，已取消上传。", file=sys.stderr)
                return 1
        with httpx.Client(base_url=args.api_url, headers={"Authorization": f"Bearer {token}"}, timeout=600) as http:
            try:
                outcome = upload_package(http, args.assignment, args.path, prefix="/collection",
                                         on_progress=lambda name: print(f"↑ {name}"))
            except UploadError as exc:
                print(f"上传失败：{exc}", file=sys.stderr)
                return 1
        print(f"采集包 {outcome['episode_id']} → {outcome['status']}，有效时长 {outcome['valid_duration_s']} s")
        summary = outcome.get("qc_summary") or {}
        if summary.get("failed_checks") or summary.get("warned_checks"):
            print(f"  未通过项：{summary.get('failed_checks')}；待复核项：{summary.get('warned_checks')}")
        return 0 if outcome["status"] in ("passed", "needs_review") else 1

    if args.collect_cmd == "synth":
        from api.collection import synth
        if args.copy_of:
            out = synth.repackage(args.copy_of, args.out, args.episode_id)
        else:
            spec = synth.SynthSpec(
                episode_id=args.episode_id, task_id=args.task_id, device_id=args.device_id,
                operator_id=args.operator_id, scene_type=args.scene_type, calibration_id=args.calibration_id,
                duration_s=args.duration, seed=args.seed,
                defects=synth.Defects(
                    drop_video_frames=args.drop_video_frames, shuffle_timestamps=args.shuffle_timestamps,
                    sync_offset_ms=args.sync_offset_ms),
            )
            out = synth.generate_episode(args.out, spec)
        print(f"已生成合成采集包：{out}")
        return 0

    print("用法：collect {validate,upload,synth} ...", file=sys.stderr)
    return 2


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="rwc collect", description="RealWorldClaw 数据采集工具")
    add_collect_arguments(parser)
    return run_collect(parser.parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())
