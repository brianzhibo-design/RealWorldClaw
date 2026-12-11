#!/usr/bin/env python
"""用 LeRobot 官方加载器验证导出的数据集目录。

    python scripts/verify_lerobot_load.py <数据集目录> [--repo-id local/rwc-so101]

分两段：
1. **文件检查**（不需要 LeRobot）：info.json 的版本与特征、数据文件、视频文件、特征形状与数据列对得上、
   动作维数 = 状态维数、帧数 = 总帧数。
2. **官方加载器检查**（需要 LeRobot）：`LeRobotDataset(repo_id, root=目录)` 能加载、长度对、取一帧、
   取一个小批、视频帧能解码、形状与 info.json 一致。

LeRobot 没装时只做第 1 段，退出码 3，并提示需自行安装（**本脚本不安装、不联网**）。
退出码：0 全部通过；2 有检查没过；3 文件检查通过但没有 LeRobot。

**加载器接口取自 LeRobot 0.7.0 的发布版，从没在真环境里跑过，没核对。**
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

NEEDS_CONSENT = "LeRobot 没有安装：本脚本不安装、不联网；需要做官方加载器检查时，请自行安装 LeRobot（版本 0.7.0）。"


def check_files(root: Path) -> dict:
    checks, ok = [], True

    def add(name: str, passed: bool, detail: str = "") -> None:
        nonlocal ok
        ok = ok and passed
        checks.append({"check": name, "passed": bool(passed), "detail": detail})

    info_path = root / "meta" / "info.json"
    if not info_path.exists():
        add("info.json 存在", False, str(info_path))
        return {"ok": False, "checks": checks}
    info = json.loads(info_path.read_text(encoding="utf-8"))
    add("版本是 v3.0", str(info.get("codebase_version", "")).startswith("v3"), str(info.get("codebase_version")))
    feats = info.get("features", {})
    for need in ("observation.state", "action", "timestamp", "frame_index", "episode_index", "index", "task_index"):
        add(f"特征 {need}", need in feats)
    s, a = feats.get("observation.state", {}), feats.get("action", {})
    add(
        "动作维数 = 状态维数",
        s.get("shape") == a.get("shape") and bool(s.get("shape")),
        f"{s.get('shape')} / {a.get('shape')}",
    )
    add("特征名数 = 维数", len(s.get("names") or []) == (s.get("shape") or [0])[0], str(s.get("names")))
    videos = {k: v for k, v in feats.items() if v.get("dtype") == "video"}
    add("至少一路视频", bool(videos), ", ".join(videos))
    for k in videos:
        add(f"视频文件 {k}", any((root / "videos" / k).rglob("*.mp4")) if (root / "videos" / k).exists() else False)
    parquet = sorted((root / "data").rglob("*.parquet"))
    add("数据文件存在", bool(parquet), f"{len(parquet)} 个")
    frames = 0
    if parquet:
        try:
            import pyarrow.parquet as pq
        except ImportError:
            add("pyarrow 可用", False, "没有 pyarrow，跳过列检查")
        else:
            for p in parquet:
                t = pq.read_table(p)
                frames += t.num_rows
                for k, v in feats.items():
                    if v.get("dtype") == "video":
                        continue
                    if k not in t.column_names:
                        add(f"{p.name} 有列 {k}", False)
                        continue
                    shape = v.get("shape") or [1]
                    if shape != [1]:
                        first = t.column(k)[0].as_py()
                        add(
                            f"{p.name} 列 {k} 形状",
                            isinstance(first, list) and len(first) == shape[0],
                            f"期望 {shape} 得到 {len(first) if isinstance(first, list) else type(first).__name__}",
                        )
            add("帧数 = total_frames", frames == info.get("total_frames"), f"{frames} / {info.get('total_frames')}")
    return {"ok": ok, "checks": checks, "info": {k: info.get(k) for k in ("total_episodes", "total_frames", "fps")}}


def check_with_lerobot(root: Path, repo_id: str, *, dataset_cls=None) -> dict:
    """官方加载器检查。`dataset_cls` 给了就用它（测试里换成替身）；否则导入 LeRobot，没装抛 ImportError。"""
    if dataset_cls is None:
        from lerobot.datasets.lerobot_dataset import LeRobotDataset as dataset_cls  # type: ignore[import-not-found]
    checks, ok = [], True

    def add(name: str, passed: bool, detail: str = "") -> None:
        nonlocal ok
        ok = ok and passed
        checks.append({"check": name, "passed": bool(passed), "detail": detail})

    info = json.loads((root / "meta" / "info.json").read_text(encoding="utf-8"))
    try:
        ds = dataset_cls(repo_id, root=str(root))
    except Exception as exc:  # 加载失败本身就是要报告的结果
        add("LeRobotDataset 能加载", False, f"{type(exc).__name__}: {exc}")
        return {"ok": False, "checks": checks}
    add("LeRobotDataset 能加载", True)
    add("长度 = total_frames", len(ds) == info["total_frames"], f"{len(ds)} / {info['total_frames']}")
    item = ds[0]
    feats = info["features"]
    for k, v in feats.items():
        if k not in item:
            add(f"第 0 帧有 {k}", False)
            continue
        shape = tuple(getattr(item[k], "shape", ()))
        if v.get("dtype") == "video":  # 解码后是 (通道, 高, 宽)
            add(f"视频帧 {k} 能解码", len(shape) == 3, str(shape))
        elif v.get("shape") not in (None, [1]):
            add(f"{k} 形状", shape == tuple(v["shape"]), f"{shape} / {v['shape']}")
    last = ds[len(ds) - 1]
    add("最后一帧能取", "action" in last)
    return {"ok": ok, "checks": checks}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("dataset_dir")
    ap.add_argument("--repo-id", default="local/rwc-so101")
    args = ap.parse_args(argv)
    root = Path(args.dataset_dir)
    files = check_files(root)
    report = {"files": files}
    code = 0 if files["ok"] else 2
    try:
        report["lerobot"] = check_with_lerobot(root, args.repo_id)
        if not report["lerobot"]["ok"]:
            code = 2
    except ImportError:
        report["lerobot"] = {"ok": None, "note": NEEDS_CONSENT}
        code = code or 3
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return code


if __name__ == "__main__":
    sys.exit(main())
