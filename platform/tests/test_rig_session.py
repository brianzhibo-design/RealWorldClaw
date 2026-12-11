"""agent 指挥采集、逐条质检与重来、LeRobot 导出、命令行。全部用模拟臂，不需要硬件。"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from api.collection import arm_format as af
from api.collection.export_lerobot_arm import export_lerobot_arm
from api.collection.export_lerobot import ExportError
from rig import sim
from rig.agent import Director, RecordingSpeaker, ScriptedModel, TaskSpec
from rig.session import AttemptPlan, BenchSession, SimOperator, build_sim_rig

pq = pytest.importorskip("pyarrow.parquet")
WIPE = TaskSpec("wipe-1", "wipe", "把桌面上的污渍擦干净", duration_s=(4.0, 60.0))
PICK = TaskSpec("pick-1", "pick_place", "把方块放进盒子", duration_s=(4.0, 60.0))


def _wall():
    return "2026-12-09T10:00:00Z"


def _session(tmp_path, plans, *, model=None, rig=None, max_attempts=3, **rig_kwargs):
    rig = rig or build_sim_rig(**rig_kwargs)
    rig.recorder.wall_time = _wall            # 录制与同步实测用同一个固定的“墙钟”，质检的实测过期判断才可比
    speaker = RecordingSpeaker()
    director = Director(model or ScriptedModel(), speaker, max_attempts=max_attempts)
    session = BenchSession(rig=rig, director=director, operator=SimOperator(rig, plans), store_dir=tmp_path / "eps",
                           operator_id="op_t", wall_time=_wall)
    session.measure_sync()
    return session, speaker


# ─── agent ───────────────────────────────────────────────

def test_instruction_text_is_the_task_label_and_model_is_replaceable(tmp_path):
    class OtherModel:
        model_id = "other-model-v2"

        def complete(self, system, user):
            return "来，擦一下桌子" if user.startswith("INSTRUCT") else "再来一次吧"

    for model in (ScriptedModel(), OtherModel()):
        session, speaker = _session(tmp_path / model.model_id, [AttemptPlan()], model=model)
        out = session.run_task(WIPE, replay=False)
        ep = af.load_arm_episode(out.accepted_path)
        assert ep.manifest.instruction == speaker.spoken[0]                      # 说出口的话 = 任务标签
        assert ep.manifest.agent["model_id"] == model.model_id
        assert ep.manifest.agent["caption"] == f"agent: {model.model_id}"       # 视频字幕随模型替换
        assert "示教键" not in ep.manifest.instruction                           # 操作提示不进标签
    assert "示教键" in speaker.spoken[1]                                         # 但会口头说一次


def test_a_failing_model_falls_back_to_a_template_and_says_so(tmp_path):
    class Broken:
        model_id = "broken-model"

        def complete(self, system, user):
            raise RuntimeError("network down")

    session, speaker = _session(tmp_path, [AttemptPlan()], model=Broken())
    out = session.run_task(WIPE, replay=False)
    ep = af.load_arm_episode(out.accepted_path)
    assert ep.manifest.instruction == "请演示：把桌面上的污渍擦干净。"
    assert ep.manifest.agent["fallback_template"] is True and ep.manifest.agent["model_id"] == "broken-model"


def test_unacceptable_model_output_is_rejected(tmp_path):
    class Rambler:
        model_id = "rambler"

        def complete(self, system, user):
            return "很长" * 400

    session, _ = _session(tmp_path, [AttemptPlan()], model=Rambler())
    ep = af.load_arm_episode(session.run_task(WIPE, replay=False).accepted_path)
    assert len(ep.manifest.instruction) < 50 and ep.manifest.agent["fallback_template"] is True


# ─── 会话：不合格就重来 ─────────────────────────────────────

def test_bad_takes_are_sent_back_until_a_good_one(tmp_path):
    session, speaker = _session(tmp_path, [AttemptPlan(bus_outage_s=(3.0, 3.4)), AttemptPlan(static=True),
                                           AttemptPlan()])
    out = session.run_task(WIPE)
    assert out.accepted and [a.verdict for a in out.attempts] == ["rejected", "rejected", "passed"]
    assert out.attempts[0].failed_checks == ["joint_gaps"] and out.attempts[1].failed_checks == ["joint_values"]
    assert any("请重新来一次" in t for t in speaker.spoken) and speaker.spoken[-1].startswith("这一条合格")
    # 每次尝试都留着完整采集包和质检报告；只有合格那条被采用
    assert all((Path(a.path) / "qc_report.json").is_file() for a in out.attempts)
    assert out.replay and out.replay["verdict"] == "passed" and out.replay["max_error_ticks"] < 60
    log = json.loads((tmp_path / "eps" / "session.json").read_text())
    assert log[0]["accepted"] and len(log[0]["attempts"]) == 3


def test_after_the_last_attempt_the_take_is_left_for_human_review(tmp_path):
    session, speaker = _session(tmp_path, [AttemptPlan(static=True)], max_attempts=2)
    out = session.run_task(WIPE)
    assert not out.accepted and len(out.attempts) == 2 and out.replay is None
    assert "人工复核" in speaker.spoken[-1]


def test_a_repeated_take_is_caught_as_duplicate(tmp_path):
    session, _ = _session(tmp_path, [AttemptPlan()], max_attempts=1)
    first = session.run_task(WIPE, replay=False)
    session.operator = SimOperator(session.rig, [AttemptPlan()])        # 同样的种子 → 同样的动作
    second = session.run_task(TaskSpec("wipe-2", "wipe", "再擦一遍", duration_s=(4.0, 60.0)), replay=False)
    assert first.accepted and not second.accepted
    assert second.attempts[0].failed_checks == ["duplicate"]


# ─── 导出 ────────────────────────────────────────────────

@pytest.fixture()
def exported(tmp_path):
    session, _ = _session(tmp_path, [AttemptPlan()], with_force=True)
    o1 = session.run_task(WIPE)
    session.operator = SimOperator(session.rig, [AttemptPlan(kind="pick_place")], seed=50)
    o2 = session.run_task(PICK)
    assert o1.accepted and o2.accepted
    recs = [{"storage_dir": o.accepted_path} for o in (o1, o2)] + [{"storage_dir": o1.replay["path"]}]
    out = tmp_path / "ds"
    summary = export_lerobot_arm(out_dir=out, episodes=recs, raw_dir=tmp_path / "raw")
    return out, summary, session, tmp_path, recs


def test_export_layout_and_features(exported):
    out, summary, *_ = exported
    assert summary["total_episodes"] == 2 and summary["total_tasks"] == 2          # 重放记录默认不导出
    info = json.loads((out / "meta/info.json").read_text())
    assert info["codebase_version"] == "v3.0" and info["fps"] == 30 and info["robot_type"] == "core-arm-bench"
    f = info["features"]
    assert f["observation.state"] == {"dtype": "float32", "shape": [6],
                                      "names": ["s1", "s2", "s3", "s4", "s5", "gripper"]}
    assert f["action"]["shape"] == [6] and f["observation.gripper_force"]["shape"] == [1]
    for cam in ("wrist", "overview"):
        v = f[f"observation.images.{cam}"]
        assert v["dtype"] == "video" and v["shape"] == [480, 640, 3] and v["info"]["has_audio"] is False
        assert len(list((out / f"videos/observation.images.{cam}/chunk-000").glob("*.mp4"))) == 2
    for rel in ("meta/stats.json", "meta/tasks.parquet", "meta/episodes/chunk-000/file-000.parquet",
                "data/chunk-000/file-000.parquet", "meta/rwc/episodes_provenance.jsonl"):
        assert (out / rel).is_file(), rel


def test_export_data_values_and_task_labels(exported):
    out, summary, session, tmp_path, _ = exported
    data = pq.read_table(out / "data/chunk-000/file-000.parquet")
    assert data.num_rows == summary["total_frames"]
    cols = data.to_pydict()
    assert cols["index"] == list(range(data.num_rows)) and sorted(set(cols["task_index"])) == [0, 1]
    assert cols["timestamp"][1] == pytest.approx(1 / 30, abs=1e-6)
    state = np.array(cols["observation.state"])
    assert state.shape[1] == 6 and np.abs(state).max() < 1.5                       # 弧度，量级合理
    first = np.array(cols["episode_index"]) == 0
    s0 = state[first]
    assert np.array(cols["action"])[first][0] == pytest.approx(s0[1], abs=1e-6)     # 动作 = 下一帧状态
    assert np.all(np.diff(np.array(cols["observation.t_ns"])[first]) > 0)
    tasks = pq.read_table(out / "meta/tasks.parquet").to_pylist()
    assert [t["task"] for t in tasks] == ["请演示：把桌面上的污渍擦干净。", "请演示：把方块放进盒子。"]
    eps = pq.read_table(out / "meta/episodes/chunk-000/file-000.parquet").to_pylist()
    assert eps[0]["tasks"] == [tasks[0]["task"]] and eps[1]["dataset_from_index"] == eps[0]["dataset_to_index"]
    for cam in ("wrist", "overview"):
        assert eps[0][f"videos/observation.images.{cam}/from_timestamp"] >= 0
    assert (tmp_path / "raw" / "wipe-1-001" / "joints.csv").is_file()
    assert not list((tmp_path / "raw").rglob("*.mp4"))


def test_provenance_carries_module_calibration_sync_operator_and_instruction(exported):
    out, *_ = exported
    rows = [json.loads(line) for line in (out / "meta/rwc/episodes_provenance.jsonl").read_text().splitlines()]
    r = rows[0]
    assert r["module_id"] == "SIM-0001" and r["operator_id"] == "op_t" and r["instruction"].startswith("请演示")
    assert r["agent"]["model_id"] == "scripted-offline" and r["calibration_id"]
    assert r["sync_measured"]["cameras"]["wrist"]["offset_ms"] == pytest.approx(3.4, abs=0.6)
    # 屏幕法的偏差含显示延迟，默认不拿来修正；只有绝对基准（LED）才修正（见 test_rig_config_led.py）
    assert r["sync_correction_applied_ms"] is None and r["sync_method"] == "screen_ms_clock"
    assert (out / "meta/rwc/calibration" / f"{r['calibration_id']}.json").is_file()
    text = (out / "meta/rwc/episodes_provenance.jsonl").read_text()
    assert "@" not in text                                                        # 只有匿名编号


def test_sync_correction_moves_joint_samples_to_the_true_capture_time(tmp_path):
    session, _ = _session(tmp_path, [AttemptPlan(kind="pick_place")],
                          camera_defects={"wrist": sim.SimCameraDefects(bias_ms=14.0),
                                          "overview": sim.SimCameraDefects(bias_ms=14.0)})
    path = session.run_task(WIPE, replay=False)       # 偏差 14 ms：质检拒收，但仍可用来比较导出
    ep_path = path.attempts[0].path
    plain = export_lerobot_arm(out_dir=tmp_path / "a", episodes=[{"storage_dir": ep_path}], apply_sync_correction=False)
    screen = export_lerobot_arm(out_dir=tmp_path / "s", episodes=[{"storage_dir": ep_path}])      # 屏幕法：默认不修正
    forced = export_lerobot_arm(out_dir=tmp_path / "b", episodes=[{"storage_dir": ep_path}], allow_screen_method=True)
    read = lambda d: np.array(pq.read_table(tmp_path / d / "data/chunk-000/file-000.parquet")  # noqa: E731
                              .to_pydict()["observation.state"])
    a, s_, b = read("a"), read("s"), read("b")
    assert plain["total_frames"] == forced["total_frames"] == screen["total_frames"]
    assert np.abs(a - s_).max() == 0 and np.abs(a - b).max() > 1e-3                 # 14 ms 的运动量
    prov = json.loads((tmp_path / "b/meta/rwc/episodes_provenance.jsonl").read_text())
    assert prov["sync_correction_applied_ms"] == pytest.approx(14.0, abs=0.7)
    assert json.loads((tmp_path / "s/meta/rwc/episodes_provenance.jsonl").read_text())[
        "sync_correction_applied_ms"] is None
    assert json.loads((tmp_path / "a/meta/rwc/episodes_provenance.jsonl").read_text())[
        "sync_correction_applied_ms"] is None


def test_no_correction_without_a_measurement(tmp_path):
    session, _ = _session(tmp_path, [AttemptPlan()])
    session.sync_measured = {}
    out = session.run_task(WIPE, replay=False)
    export_lerobot_arm(out_dir=tmp_path / "d", episodes=[{"storage_dir": out.attempts[0].path}])
    prov = json.loads((tmp_path / "d/meta/rwc/episodes_provenance.jsonl").read_text())
    assert prov["sync_correction_applied_ms"] is None and prov["sync_measured"] == {}


def test_force_feature_only_when_every_episode_has_it(tmp_path):
    session, _ = _session(tmp_path, [AttemptPlan()], with_force=True)
    with_force = session.run_task(WIPE, replay=False).accepted_path
    session.rig.recorder.force = None
    session.operator = SimOperator(session.rig, [AttemptPlan()], seed=9)
    without = session.run_task(PICK, replay=False).accepted_path
    summary = export_lerobot_arm(out_dir=tmp_path / "d", episodes=[{"storage_dir": with_force},
                                                                    {"storage_dir": without}])
    assert summary["with_force"] is False
    assert "observation.gripper_force" not in json.loads((tmp_path / "d/meta/info.json").read_text())["features"]


def test_export_can_include_replays_and_refuses_mixed_configs(exported, tmp_path):
    out, _, session, work, recs = exported
    both = export_lerobot_arm(out_dir=work / "ds2", episodes=recs, include_replays=True)
    assert both["total_episodes"] == 3
    other = build_sim_rig()
    other.config.sample_hz = 100.0
    other.config.cameras[0].fps = 25
    other.config.cameras[0].primary = True
    o_session, _ = _session(tmp_path / "other", [AttemptPlan()], rig=other)
    o_path = o_session.run_task(WIPE, replay=False).attempts[0].path
    with pytest.raises(ExportError):
        export_lerobot_arm(out_dir=work / "ds3", episodes=[recs[0], {"storage_dir": o_path}])
    with pytest.raises(ExportError):
        export_lerobot_arm(out_dir=work / "ds4", episodes=[recs[2]])        # 只有重放记录 → 没有可导出的


# ─── 命令行 ──────────────────────────────────────────────

def test_cli_sim_session_runs_the_whole_flow(tmp_path, capsys):
    from cli.rig_cli import main
    assert main(["sim-session", "--out", str(tmp_path / "demo"), "--defective-first", "--with-force"]) == 0
    text = capsys.readouterr().out
    assert "请重新来一次" in text and "已导出 2 条" in text
    info = json.loads((tmp_path / "demo/lerobot_v3/meta/info.json").read_text())
    assert info["total_episodes"] == 2
    eps = sorted((tmp_path / "demo/episodes").glob("*-00?"))
    assert main(["qc", str(eps[-1])]) in (0, 1)
    assert main(["write-config", str(tmp_path / "cfg.json")]) == 0
    from rig.config import load_config
    assert load_config(tmp_path / "cfg.json").joint_names() == ["s1", "s2", "s3", "s4", "s5", "gripper"]
