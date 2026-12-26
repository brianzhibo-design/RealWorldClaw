"""离线体检：用合成的 LeRobot v2.1 / v3.0 目录测读取与各条规则（含注入的故障）。"""
import json

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from api.collection.lerobot_read import LeRobotData, LeRobotReadError
from api.collection.lerobot_scan import ScanConfig, scan_dataset, detect_unit

FPS = 30
NAMES = ["shoulder_pan", "shoulder_lift", "elbow_flex", "wrist_flex", "wrist_roll", "gripper"]


def make_traj(n, seed, fault=None):
    r = np.random.default_rng(seed)
    t = np.arange(n) / FPS
    ph = r.uniform(0, 6, 6)
    act = np.stack([30 * np.sin(0.6 * t + ph[i]) for i in range(6)], 1)
    act[:, 5] = 30 + 25 * np.sin(0.8 * t + ph[5])          # 夹爪
    st = np.vstack([act[:1], act[:-1]]) * 0.98              # 状态落后一帧
    if fault == "stuck":
        st[20:80, 1] = st[20, 1]
    if fault == "jump":
        st[50, 2] += 200
    if fault == "still":
        act[:] = act[0]
        st[:] = st[0]
    return st, act


def write_info(root, version, n_eps, total):
    meta = root / "meta"
    meta.mkdir(parents=True)
    info = {"codebase_version": version, "fps": FPS, "robot_type": "so100", "total_episodes": n_eps,
            "total_frames": total, "chunks_size": 1000,
            "features": {"observation.state": {"dtype": "float32", "shape": [6], "names": NAMES},
                         "action": {"dtype": "float32", "shape": [6], "names": NAMES},
                         "observation.images.cam": {"dtype": "video", "shape": [240, 320, 3]},
                         "timestamp": {"dtype": "float32", "shape": [1]}}}
    return meta, info


def table(st, act, ep, ts=None):
    n = len(st)
    return pa.table({"observation.state": pa.array(st.tolist(), pa.list_(pa.float32())),
                     "action": pa.array(act.tolist(), pa.list_(pa.float32())),
                     "timestamp": (np.arange(n) / FPS if ts is None else ts).astype(np.float32),
                     "frame_index": np.arange(n), "episode_index": np.full(n, ep)})


FAULTS = {3: "stuck", 5: "jump", 7: "still"}


def build_v2(root):
    trajs = [make_traj(200 + 3 * i, i, FAULTS.get(i)) for i in range(25)]
    meta, info = write_info(root, "v2.1", 25, sum(len(t[0]) for t in trajs))
    info["data_path"] = "data/chunk-{episode_chunk:03d}/episode_{episode_index:06d}.parquet"
    info["video_path"] = "videos/chunk-{episode_chunk:03d}/{video_key}/episode_{episode_index:06d}.mp4"
    (meta / "info.json").write_text(json.dumps(info))
    lines = []
    for i, (st, act) in enumerate(trajs):
        d = root / "data" / "chunk-000"
        d.mkdir(parents=True, exist_ok=True)
        pq.write_table(table(st, act, i), d / f"episode_{i:06d}.parquet")
        lines.append(json.dumps({"episode_index": i, "tasks": ["pick"], "length": len(st)}))
    (meta / "episodes.jsonl").write_text("\n".join(lines))


def build_v3(root):
    trajs = [make_traj(200 + 3 * i, i, FAULTS.get(i)) for i in range(25)]
    meta, info = write_info(root, "v3.0", 25, sum(len(t[0]) for t in trajs))
    info["data_path"] = "data/chunk-{chunk_index:03d}/file-{file_index:03d}.parquet"
    info["video_path"] = "videos/{video_key}/chunk-{chunk_index:03d}/file-{file_index:03d}.mp4"
    (meta / "info.json").write_text(json.dumps(info))
    tabs, rows, t0 = [], [], 0.0
    for i, (st, act) in enumerate(trajs):
        tabs.append(table(st, act, i))
        n = len(st)
        rows.append({"episode_index": i, "length": n, "tasks": ["pick"], "data/chunk_index": 0, "data/file_index": 0,
                     "videos/observation.images.cam/chunk_index": 0, "videos/observation.images.cam/file_index": 0,
                     "videos/observation.images.cam/from_timestamp": t0,
                     "videos/observation.images.cam/to_timestamp": t0 + n / FPS - (1.0 if i == 9 else 0.0)})
        t0 += n / FPS
    (root / "data" / "chunk-000").mkdir(parents=True)
    pq.write_table(pa.concat_tables(tabs), root / "data" / "chunk-000" / "file-000.parquet")
    (meta / "episodes" / "chunk-000").mkdir(parents=True)
    pq.write_table(pa.Table.from_pylist(rows), meta / "episodes" / "chunk-000" / "file-000.parquet")


@pytest.mark.parametrize("build,ver", [(build_v2, "v2.1"), (build_v3, "v3.0")])
def test_reads_and_flags(tmp_path, build, ver):
    build(tmp_path)
    ds = LeRobotData(tmp_path)
    assert ds.version == ver and len(ds.episodes) == 25
    out = scan_dataset(ds, label="syn")
    by = {r["episode_id"].split(":")[1]: r for r in out["reports"]}

    def status(i, cid):
        return next(c for c in by[str(i)]["checks"] if c["id"] == cid)["status"]

    assert status(3, "state_stuck") in ("warn", "fail")
    assert status(5, "joint_values") == "fail"
    assert status(7, "joint_values") == "fail"
    assert status(0, "state_stuck") == "pass" and status(0, "joint_values") == "pass"
    assert status(0, "completeness") == "skipped" and status(0, "sync") == "skipped"
    assert status(0, "tracking") == "pass"
    assert status(0, "video_freeze") == "skipped"                 # 没下载视频：未评估，不是通过
    assert by["0"]["verdict"] == "passed"
    if ver == "v3.0":
        assert status(9, "video_window") == "fail" and status(0, "video_window") == "pass"
    assert next(c for c in by["0"]["checks"] if c["id"] == "state_stuck")["offline_new"] is True
    assert next(c for c in by["0"]["checks"] if c["id"] == "joint_values")["offline_new"] is False


def test_rejects_unknown_version(tmp_path):
    (tmp_path / "meta").mkdir()
    (tmp_path / "meta" / "info.json").write_text(json.dumps({"codebase_version": "v1.6", "fps": 30}))
    with pytest.raises(LeRobotReadError):
        LeRobotData(tmp_path)


def test_unit_detection():
    assert detect_unit(np.random.default_rng(0).uniform(-1.5, 1.5, 1000))["unit"] == "radian"
    assert detect_unit(np.random.default_rng(0).uniform(-100, 100, 1000))["unit"] == "normalized_±100"
    assert detect_unit(np.random.default_rng(0).uniform(-170, 170, 1000))["unit"] == "degree"


def test_duplicate_and_config(tmp_path):
    build_v2(tmp_path)
    ds = LeRobotData(tmp_path)
    cfg = ScanConfig()
    assert cfg.to_dict()["max_speed_deg_s"] > 0
    out = scan_dataset(ds, label="syn", episodes=[0, 1])
    assert out["episodes_scanned"] == 2 and out["episodes_total"] == 25


def test_injection_functions_are_deterministic_and_change_what_they_say(tmp_path):
    import random
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
    import public_scan_inject as inj
    from api.collection.lerobot_scan import prepare

    build_v2(tmp_path)
    ds = LeRobotData(tmp_path)
    unit = detect_unit(ds.arrays(ds.episodes[0])["state"])
    p = prepare(ds, ds.episodes[0], unit, "syn")
    a, ea = inj.inj_drop(p, random.Random(1), k=3)
    b, eb = inj.inj_drop(p, random.Random(1), k=3)
    assert ea == eb and len(a.t) == len(p.t) - 3 and np.array_equal(a.t, b.t)
    r, er = inj.inj_drop(p, random.Random(1), k=3, renumber=True)
    assert np.allclose(np.diff(r.t), 1 / FPS)
    s, es = inj.inj_stuck(p, random.Random(2), seconds=1.0)
    j = p.names.index(es["joint"])
    seg = s.state_deg[es["frame"]:es["frame"] + int(FPS), j]
    assert np.ptp(seg) == 0 and np.ptp(p.state_deg[es["frame"]:es["frame"] + int(FPS), j]) > 0
    g, eg = inj.inj_ts_gap(p, random.Random(3), ms=400.0)
    assert abs((g.t[eg["frame"]] - g.t[eg["frame"] - 1]) - (1 / FPS + 0.4)) < 1e-6
