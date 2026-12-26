"""注入测试：从公开数据集里挑“干净”的条，人为制造已知问题，用现在的阈值跑体检（不调阈值），统计检出/漏检。

用法（读下载数据的 Python 加 -I）：
  python -I public_scan_inject.py --repo-platform <platform 目录> --data <数据根目录> --out <输出目录>
      [--n 12] [--seed 20261210]
读 <out>/scan_*.json（run_scan 的结果），写 <out>/inject_results.json 与 inject_summary.json。

“干净”的定义：这条在原体检里除 gripper_closed_empty（已知高误报）外没有任何规则标出。
所以对照条（不注入）上的误报在构造上基本为 0，只能说明“注入流程本身没引入误报”；
规则在真实未筛选数据上的误报要看误报抽查。
每个配置在不同的干净条上各注入 n 处（每条只注入一处），位置随机，固定种子。
"""
from __future__ import annotations

import argparse
import dataclasses
import json
import random
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

HIT = ("warn", "fail")


def _hit(rep: dict, rid: str) -> bool:
    return any(c["id"] == rid and c["status"] in HIT for c in rep["checks"])


def _msg(rep: dict, rid: str) -> str:
    return next((c["message"] for c in rep["checks"] if c["id"] == rid), "")


def _motion(arr: np.ndarray, a: int, b: int) -> float:
    return float(np.ptp(arr[a:b + 1])) if b > a else 0.0


# ───────── 注入函数：输入 Prepared（会复制），返回 (新 Prepared, 描述 dict) 或 None（找不到合适位置）─────────
def inj_ts_duplicate(p, rnd, **kw):
    i = rnd.randrange(5, len(p.t) - 5)
    t = p.t.copy()
    t[i] = t[i - 1]
    return dataclasses.replace(p, t=t), {"frame": i}


def inj_ts_backward(p, rnd, **kw):
    i = rnd.randrange(5, len(p.t) - 5)
    t = p.t.copy()
    t[i] = t[i - 1] - 1.0 / p.fps
    return dataclasses.replace(p, t=t), {"frame": i}


def inj_ts_gap(p, rnd, ms: float = 100.0, **kw):
    i = rnd.randrange(5, len(p.t) - 5)
    t = p.t.copy()
    t[i:] += ms / 1000.0
    return dataclasses.replace(p, t=t), {"frame": i, "gap_ms": ms}


def inj_drop(p, rnd, k: int = 2, renumber: bool = False, **kw):
    n = len(p.t)
    i = rnd.randrange(5, n - k - 5)
    keep = np.r_[0:i, i + k:n]
    t = p.t[keep]
    if renumber:                      # 时间戳按帧号重排：LeRobot 的 timestamp 本来就是 frame_index/fps
        t = np.arange(len(keep)) / p.fps
    q = dataclasses.replace(p, t=t, state_deg=p.state_deg[keep], action_deg=p.action_deg[keep])
    return q, {"frame": i, "dropped": k}


def inj_stuck(p, rnd, seconds: float = 1.0, **kw):
    n, L = len(p.t), int(round(seconds * p.fps))
    lag = int(round(0.3 * p.fps))
    cands = []
    for j in p.arm_idx:
        for a in range(5, n - L - 5):
            if _motion(p.action_deg[:, j], a, a + max(L - lag, 1)) >= 12.0:     # 动作确实在动（规则定义的前提）
                cands.append((a, j))
    if not cands:
        return None
    a, j = rnd.choice(cands)
    s = p.state_deg.copy()
    s[a:a + L, j] = s[a, j]
    return dataclasses.replace(p, state_deg=s), {"frame": a, "joint": p.names[j], "seconds": seconds}


def inj_jump(p, rnd, deg: float = 40.0, **kw):
    n = len(p.t)
    i = rnd.randrange(5, n - 5)
    j = rnd.choice(p.arm_idx)
    s = p.state_deg.copy()
    s[i, j] += deg * rnd.choice([-1, 1])
    return dataclasses.replace(p, state_deg=s), {"frame": i, "joint": p.names[j], "deg": deg}


def inj_video_freeze(p, rnd, frames, times, seconds: float = 1.5, **kw):
    """返回 (p, 描述, 新的抽样帧)。冻结窗口选在关节确实在动的地方。"""
    dt = times[1] - times[0]
    m = max(2, int(round(seconds / dt)))
    cands = []
    for a in range(1, len(frames) - m - 1):
        f0, f1 = int(times[a] * p.fps), int(times[a + m - 1] * p.fps)
        if max(_motion(p.state_deg[:, j], f0, f1) for j in p.arm_idx) >= 10.0:
            cands.append(a)
    if not cands:
        return None
    a = rnd.choice(cands)
    fr = list(frames)
    for k in range(a, a + m):
        fr[k] = fr[a]
    return p, {"start_s": round(float(times[a]), 2), "seconds": seconds}, fr


# 配置：(类别, 参数名, 函数, 参数, 期望由哪些规则检出, 是否需要视频, 说明)
CONFIGS = [
    ("时间戳", "重复(t[i]=t[i-1])", inj_ts_duplicate, {}, ["timestamps_monotonic"], False),
    ("时间戳", "倒退(t[i]=t[i-1]-1帧)", inj_ts_backward, {}, ["timestamps_monotonic"], False),
    ("时间戳", "间隔 100 ms", inj_ts_gap, {"ms": 100.0}, ["joint_gaps", "rates"], False),
    ("时间戳", "间隔 400 ms", inj_ts_gap, {"ms": 400.0}, ["joint_gaps", "rates"], False),
    ("丢帧(时间戳保留)", "删 2 帧", inj_drop, {"k": 2}, ["joint_gaps", "rates", "video"], False),
    ("丢帧(时间戳保留)", "删 5 帧", inj_drop, {"k": 5}, ["joint_gaps", "rates", "video"], False),
    ("丢帧(时间戳保留)", "删 15 帧", inj_drop, {"k": 15}, ["joint_gaps", "rates", "video"], False),
    ("丢帧(时间戳重排)", "删 2 帧", inj_drop, {"k": 2, "renumber": True}, ["joint_values", "video"], False),
    ("丢帧(时间戳重排)", "删 5 帧", inj_drop, {"k": 5, "renumber": True}, ["joint_values", "video"], False),
    ("丢帧(时间戳重排)", "删 15 帧", inj_drop, {"k": 15, "renumber": True}, ["joint_values", "video"], False),
    ("关节状态卡住", "0.4 s（低于规则下限 0.5 s）", inj_stuck, {"seconds": 0.4}, ["state_stuck"], False),
    ("关节状态卡住", "1.0 s", inj_stuck, {"seconds": 1.0}, ["state_stuck"], False),
    ("关节状态卡住", "2.5 s", inj_stuck, {"seconds": 2.5}, ["state_stuck"], False),
    ("关节跳变", "单帧 +20°", inj_jump, {"deg": 20.0}, ["joint_values"], False),
    ("关节跳变", "单帧 +40°", inj_jump, {"deg": 40.0}, ["joint_values"], False),
    ("关节跳变", "单帧 +90°", inj_jump, {"deg": 90.0}, ["joint_values"], False),
    ("关节跳变", "单帧 +200°", inj_jump, {"deg": 200.0}, ["joint_values"], False),
    ("画面冻结", "0.6 s（低于规则下限 1 s）", inj_video_freeze, {"seconds": 0.6}, ["video_freeze"], True),
    ("画面冻结", "1.5 s", inj_video_freeze, {"seconds": 1.5}, ["video_freeze"], True),
    ("画面冻结", "3.0 s", inj_video_freeze, {"seconds": 3.0}, ["video_freeze"], True),
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo-platform", required=True)
    ap.add_argument("--data", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--n", type=int, default=12)
    ap.add_argument("--seed", type=int, default=20261210)
    a = ap.parse_args()
    sys.path.insert(0, a.repo_platform)
    from api.collection.lerobot_read import LeRobotData
    from api.collection.lerobot_scan import ScanConfig, decode_samples, prepare, scan_episode

    out, data = Path(a.out), Path(a.data)
    scans = [json.loads(p.read_text()) for p in sorted(out.glob("scan_*.json"))]
    sc, rnd = ScanConfig(), random.Random(a.seed)
    dsets, pool = {}, []                                   # pool: (dataset, episode, has_video)
    for s in scans:
        ds = LeRobotData(data / s["dataset"].replace("/", "__"))
        dsets[s["dataset"]] = (ds, s)
        for r in s["reports"]:
            bad = [c["id"] for c in r["checks"] if c["status"] in HIT and c["id"] != "gripper_closed_empty"]
            if bad:
                continue
            ep = int(r["episode_id"].split(":")[-1])
            e = next(x for x in ds.episodes if x.index == ep)
            ref = e.videos.get(s["video_cam"]) if s.get("video_cam") else None
            pool.append((s["dataset"], ep, bool(ref is not None and ds.has_video(ref))))
    print("clean pool", len(pool), "with video", sum(1 for x in pool if x[2]))

    def run(dataset, ep_idx, p_mod=None, video=None, inject=None):
        ds, s = dsets[dataset]
        e = next(x for x in ds.episodes if x.index == ep_idx)
        lengths = [x.length for x in ds.episodes]
        p = prepare(ds, e, s["unit"], dataset)
        extra, vs = {}, None
        if video:
            cam = s["video_cam"]
            got = decode_samples(ds, e, cam, sc)
            vs = {cam: got}
        if inject is not None:
            fn, kw = inject
            if video:
                res = fn(p, rnd, frames=vs[cam][1], times=vs[cam][0], **kw)
                if res is None:
                    return None
                p, extra, fr = res
                vs = {cam: (vs[cam][0], fr)}
            else:
                res = fn(p, rnd, **kw)
                if res is None:
                    return None
                p, extra = res
        gr = tuple(s["grip_range"]) if s.get("grip_range") else None
        rep = scan_episode(ds, p, scan=sc, lengths=lengths, idx=[x.index for x in ds.episodes].index(ep_idx),
                           grip_range=gr, fingerprints={}, video_samples=vs)
        return rep, extra

    rows = []
    for cat, name, fn, kw, expect, need_video in CONFIGS:
        cand = [x for x in pool if (x[2] or not need_video)]
        rnd.shuffle(cand)
        done = 0
        for dataset, ep, hv in cand:
            if done >= a.n:
                break
            res = run(dataset, ep, video=need_video, inject=(fn, kw))
            if res is None:
                continue
            rep, extra = res
            flagged = {c["id"] for c in rep["checks"] if c["status"] in HIT and c["id"] != "gripper_closed_empty"}
            rows.append({"cat": cat, "name": name, "dataset": dataset, "episode": ep, "extra": extra, "expect": expect,
                         "detected": bool(flagged & set(expect)), "flagged": sorted(flagged),
                         "msgs": {r: _msg(rep, r)[:80] for r in expect if _hit(rep, r)}})
            done += 1
        print(cat, name, "injected", done)
    # 对照：不注入
    ctrl = rnd.sample(pool, min(60, len(pool)))
    crow = []
    for dataset, ep, hv in ctrl:
        rep, _ = run(dataset, ep, video=hv)
        flagged = sorted({c["id"] for c in rep["checks"] if c["status"] in HIT})
        crow.append({"dataset": dataset, "episode": ep, "video": hv, "flagged": flagged})
    (out / "inject_results.json").write_text(json.dumps({"rows": rows, "controls": crow, "seed": a.seed, "n": a.n},
                                                          ensure_ascii=False, indent=1))
    agg = defaultdict(lambda: [0, 0])
    for r in rows:
        agg[(r["cat"], r["name"])][0] += 1
        agg[(r["cat"], r["name"])][1] += int(r["detected"])
    for k, (n, d) in agg.items():
        print(f"{k[0]:12s} {k[1]:32s} 注入 {n:2d} 检出 {d:2d}")
    cf = [c for c in crow if c["flagged"]]
    print("对照", len(crow), "条，被标出", len(cf), [(c["dataset"], c["episode"], c["flagged"]) for c in cf][:5])


if __name__ == "__main__":
    main()
