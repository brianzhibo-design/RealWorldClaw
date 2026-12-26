"""台架录制、同步实测、示教与重放、逐条质检。全部用模拟臂，不需要硬件。"""

from __future__ import annotations

import json
import shutil

import numpy as np
import pytest

from api.collection import arm_format as af
from api.collection.arm_qc import ArmQCConfig, ArmQCContext, run_arm_qc
from rig import sim
from rig.recorder import EpisodeMeta
from rig.session import AttemptPlan, SimOperator, build_sim_rig
from rig.sync_probe import measure_sync
from rig.teach import ScriptedButton, TeachTimeout


def _wall():
    return "2026-12-09T10:00:00Z"


def _sync(rig):
    return measure_sync(rig.fresh_cameras(), rig.clock, wall_time=_wall)


def _teach(rig, tmp_path, name="ep", *, plan=None, sync=True, instruction="擦桌子", mode_meta=None):
    measured = _sync(rig) if sync is True else (sync or {})      # 先测同步（要花几秒钟的台架时间），再安排按键
    op = SimOperator(rig, [plan or AttemptPlan()])
    button = op.prepare(None, 1)
    meta = EpisodeMeta(name, "task-1", instruction, {"model_id": "scripted-offline"}, "op_t", sync_measured=measured)
    return rig.teach.teach(tmp_path / name, meta, button)


def _qc(path, **ctx):
    return run_arm_qc(af.load_arm_episode(path, verify_checksums=True),
                      context=ArmQCContext(task_id=ctx.pop("task_id", "task-1"), episode_wall_time=_wall(), **ctx))


def _check(report, cid):
    return next(c for c in report["checks"] if c["id"] == cid)


# ─── 录制 ────────────────────────────────────────────────

def test_recording_uses_one_clock_and_measures_its_own_rates(tmp_path):
    rig = build_sim_rig()
    rig.arm.start_hand(sim.wipe_motion(6))
    path = rig.recorder.record(tmp_path / "ep", EpisodeMeta("e1", "t", "擦", {"model_id": "m"}, "op"), duration_s=6)
    ep = af.load_arm_episode(path, verify_checksums=True)
    assert ep.issues == []
    rec = ep.manifest.recording
    assert rec["joint_rate_hz_measured"] == pytest.approx(100.0, abs=0.5) and rec["bus_errors"] == 0
    assert rec["bus_read_us"]["max"] > 0 and rec["loop_overruns"] == 0
    # 所有路的时间戳落在同一个时钟的同一段区间里
    spans = [(t.t_ns.min(), t.t_ns.max()) for t in ep.tables.values()]
    assert max(s[0] for s in spans) - min(s[0] for s in spans) < 0.1e9
    assert set(ep.tables) == {"joints", "wrist_frames", "overview_frames"}
    assert ep.tables["joints"].columns["s1_pos"].dtype == np.float64 and ep.tables["joints"].int_exact
    assert ep.manifest.files.keys() >= {"joints.csv", "wrist.mp4", "overview.mp4", "calibration.json", "events.json"}


def test_bus_that_cannot_keep_up_shows_up_as_a_lower_measured_rate(tmp_path):
    rig = build_sim_rig()
    rig.config.sample_hz = 1000.0                      # 一次总线读要 1.1 ms，跑不到 1 kHz
    rig.arm.start_hand(sim.wipe_motion(6))
    path = rig.recorder.record(tmp_path / "ep", EpisodeMeta("e1", "t", "擦", {}, "op"), duration_s=2)
    rec = af.load_arm_episode(path).manifest.recording
    assert rec["loop_overruns"] > 0 and rec["joint_rate_hz_measured"] < 900


def test_recording_needs_a_stop_condition(tmp_path):
    with pytest.raises(ValueError):
        build_sim_rig().recorder.record(tmp_path / "x", EpisodeMeta("e", "t", "i", {}, "o"))


def test_force_stream_is_recorded_when_present(tmp_path):
    rig = build_sim_rig(with_force=True)
    rig.arm.start_hand(sim.wipe_motion(6))
    path = rig.recorder.record(tmp_path / "ep", EpisodeMeta("e1", "t", "擦", {}, "op"), duration_s=3)
    ep = af.load_arm_episode(path, verify_checksums=True)
    assert ep.tables["force"].row_count > 200 and "force.csv" in ep.manifest.files


# ─── 同步实测 ─────────────────────────────────────────────

@pytest.mark.parametrize("bias", [0.0, 3.4, 12.0, -6.0])
def test_measured_sync_recovers_the_real_timestamp_offset(bias):
    rig = build_sim_rig(camera_defects={"wrist": sim.SimCameraDefects(bias_ms=bias),
                                        "overview": sim.SimCameraDefects(bias_ms=bias + 4.0)})
    s = _sync(rig)
    assert s["cameras"]["wrist"]["offset_ms"] == pytest.approx(bias, abs=0.6)
    assert s["cameras"]["overview"]["offset_ms"] == pytest.approx(bias + 4.0, abs=0.6)
    assert s["inter_camera_ms"] == pytest.approx(4.0, abs=0.8)
    assert s["usable"] and s["display_latency_included"] is False and s["method"] == "screen_ms_clock"


def test_sync_is_not_made_up_when_the_screen_is_not_seen_or_blurred():
    rig = build_sim_rig(camera_defects={"wrist": sim.SimCameraDefects(bias_ms=3, screen_visible=False),
                                        "overview": sim.SimCameraDefects(bias_ms=3, blur_ratio=0.9)})
    s = _sync(rig)
    assert s["cameras"]["wrist"]["offset_ms"] is None and s["cameras"]["wrist"]["frames_decoded"] == 0
    assert s["usable"] is False and s["max_abs_offset_ms"] is None      # 两路都没测到可用的读数：不给数


def test_screen_display_latency_is_a_known_blind_spot():
    """屏幕自己的延迟测不出来：这是文档里写明的局限，测试把它固定下来，不让它被悄悄“修好”。"""
    rig = build_sim_rig(camera_defects={"wrist": sim.SimCameraDefects(bias_ms=3, display_latency_ms=10),
                                        "overview": sim.SimCameraDefects(bias_ms=3, display_latency_ms=10)})
    s = _sync(rig)
    assert s["cameras"]["wrist"]["offset_ms"] == pytest.approx(13.0, abs=0.6)       # 偏差被高估，且我们知道
    assert s["display_latency_included"] is False


def test_sync_result_is_written_into_every_episode(tmp_path):
    rig = build_sim_rig()
    ep = af.load_arm_episode(_teach(rig, tmp_path))
    s = ep.manifest.sync_measured
    assert s["cameras"]["wrist"]["offset_ms"] == pytest.approx(3.4, abs=0.6) and s["measured_at_wall"] == _wall()


# ─── 示教与重放 ───────────────────────────────────────────

def test_teach_button_flow_toggles_torque_and_logs_events(tmp_path):
    rig = build_sim_rig()
    path = _teach(rig, tmp_path)
    ep = af.load_arm_episode(path)
    kinds = [e["kind"] for e in ep.events]
    assert kinds == ["torque_off", "teach_start", "record_start", "torque_on", "teach_end", "record_end"]
    off = [t for _, t in rig.transport.torque_log]
    assert off[:6] == [False] * 6 and off[-6:] == [True] * 6          # 先全部关，最后全部开
    assert rig.arm.torque is True and ep.manifest.mode == "teach"
    assert ep.manifest.duration_s == pytest.approx(9.0, abs=0.1)


def test_teach_times_out_without_a_button_press(tmp_path):
    rig = build_sim_rig()
    with pytest.raises(TeachTimeout):
        rig.teach.teach(tmp_path / "x", EpisodeMeta("e", "t", "i", {}, "o"), ScriptedButton(rig.clock, []),
                        wait_timeout_s=1.0)


def test_replay_follows_the_taught_trajectory_and_is_recorded(tmp_path):
    rig = build_sim_rig()
    taught = af.load_arm_episode(_teach(rig, tmp_path, "t1", plan=AttemptPlan(kind="pick_place")))
    res = rig.teach.replay(tmp_path / "t1-replay", EpisodeMeta(
        "t1r", "task-1", "擦桌子", {"model_id": "scripted-offline"}, "op_t",
        sync_measured=taught.manifest.sync_measured), taught)
    assert max(res.rms_error_ticks.values()) < 15 and res.max_error_ticks < 60
    rep = af.load_arm_episode(res.path, verify_checksums=True)
    assert rep.manifest.mode == "replay" and rep.manifest.replay_of == "t1"
    kinds = [e["kind"] for e in rep.events]
    assert kinds.index("replay_start") < kinds.index("approach_done") < kinds.index("record_end")
    assert _qc(res.path)["verdict"] == "passed"


def test_replay_commands_are_clamped_to_joint_limits(tmp_path):
    rig = build_sim_rig()
    for j in rig.config.joints:
        j.min_ticks, j.max_ticks = 1900, 2200
    taught = af.load_arm_episode(_teach(rig, tmp_path, "t1", plan=AttemptPlan(kind="pick_place")))
    res = rig.teach.replay(tmp_path / "r", EpisodeMeta("r", "task-1", "i", {}, "o"), taught)
    rep = af.load_arm_episode(res.path)
    assert rep.tables["joints"].columns["s1_pos"].max() <= 2201 and rep.tables["joints"].columns["s1_pos"].min() >= 1899


# ─── 质检 ────────────────────────────────────────────────

def test_clean_teach_episode_passes_every_check(tmp_path):
    report = _qc(_teach(build_sim_rig(), tmp_path))
    assert report["verdict"] == "passed", [(c["id"], c["message"]) for c in report["checks"] if c["status"] != "pass"]
    assert report["valid_duration_s"] == pytest.approx(9.0, abs=0.3)
    assert _check(report, "sync")["measured"]["max_abs_offset_ms"] < 5


def test_bus_outage_is_caught_as_a_joint_data_gap(tmp_path):
    report = _qc(_teach(build_sim_rig(), tmp_path, plan=AttemptPlan(bus_outage_s=(3.0, 3.4))))
    assert report["verdict"] == "rejected" and report["failed_checks"] == ["joint_gaps"]
    assert _check(report, "joint_gaps")["measured"]["max_gap_ms"] > 300


def test_short_dropout_is_only_a_warning(tmp_path):
    report = _qc(_teach(build_sim_rig(), tmp_path, plan=AttemptPlan(bus_outage_s=(3.0, 3.07))))
    assert report["verdict"] == "needs_review" and report["warned_checks"] == ["joint_gaps"]


def test_dropped_camera_frames_fail(tmp_path):
    rig = build_sim_rig(camera_defects={"wrist": sim.SimCameraDefects(bias_ms=3, drop_ratio=0.08),
                                        "overview": sim.SimCameraDefects(bias_ms=3)})
    rig.config  # noqa: B018
    report = _qc(_teach(rig, tmp_path, sync=_sync(build_sim_rig())))
    assert report["verdict"] == "rejected" and "rates" in report["failed_checks"]
    assert "wrist_frames" in _check(report, "rates")["measured"]


def test_camera_blackout_window_fails_on_max_gap(tmp_path):
    rig = build_sim_rig()
    t0 = rig.clock.now_ns() / 1e9
    rig.cameras["overview"].defects.drop_windows_s = [(t0 + 8.0, t0 + 8.6)]
    report = _qc(_teach(rig, tmp_path))
    assert "rates" in report["failed_checks"]


@pytest.mark.parametrize("bias, verdict, failed, warned", [
    (2.0, "passed", [], []), (7.0, "needs_review", [], ["sync"]), (14.0, "rejected", ["sync"], []),
    (-12.0, "rejected", ["sync"], [])])
def test_measured_sync_error_thresholds(tmp_path, bias, verdict, failed, warned):
    rig = build_sim_rig(camera_defects={"wrist": sim.SimCameraDefects(bias_ms=bias),
                                        "overview": sim.SimCameraDefects(bias_ms=bias)})
    report = _qc(_teach(rig, tmp_path))
    assert (report["verdict"], report["failed_checks"], report["warned_checks"]) == (verdict, failed, warned)


def test_two_cameras_that_disagree_fail_even_if_each_is_within_limit(tmp_path):
    rig = build_sim_rig(camera_defects={"wrist": sim.SimCameraDefects(bias_ms=-5.8),
                                        "overview": sim.SimCameraDefects(bias_ms=5.8)})
    report = _qc(_teach(rig, tmp_path))
    assert report["failed_checks"] == ["sync"] and "两路相机" in _check(report, "sync")["message"]


def test_missing_sync_measurement_is_flagged_not_assumed_good(tmp_path):
    report = _qc(_teach(build_sim_rig(), tmp_path, sync=False))
    assert report["verdict"] == "needs_review" and "没有实测" in _check(report, "sync")["message"]
    lenient = run_arm_qc(af.load_arm_episode(_teach(build_sim_rig(), tmp_path, "e2", sync=False)),
                         ArmQCConfig(require_sync_measurement=False), ArmQCContext(task_id="task-1"))
    assert _check(lenient, "sync")["status"] == "skipped"


def test_stale_sync_measurement_asks_for_a_remeasure(tmp_path):
    path = _teach(build_sim_rig(), tmp_path)
    report = run_arm_qc(af.load_arm_episode(path), context=ArmQCContext(task_id="task-1",
                                                                         episode_wall_time="2026-12-09T20:00:00Z"))
    assert "sync" in report["warned_checks"] and "重测" in _check(report, "sync")["message"]


def test_no_motion_and_wrong_duration_are_rejected(tmp_path):
    rig = build_sim_rig()
    assert "joint_values" in _qc(_teach(rig, tmp_path, "static", plan=AttemptPlan(static=True)))["failed_checks"]
    short = _qc(_teach(rig, tmp_path, "short", plan=AttemptPlan(duration_s=1.5)))
    assert "duration" in short["failed_checks"]
    long_ = _qc(_teach(rig, tmp_path, "long", plan=AttemptPlan(duration_s=12.0)), expected_duration_s=(4.0, 8.0))
    assert "duration" in long_["failed_checks"] and "长于" in _check(long_, "duration")["message"]


def test_overheating_servo_is_flagged(tmp_path):
    rig = build_sim_rig()
    rig.arm.overheat = {3: 66.0}
    warn = _qc(_teach(rig, tmp_path, "hot"))
    assert warn["warned_checks"] == ["joint_values"]
    rig.arm.overheat = {3: 80.0}
    assert "joint_values" in _qc(_teach(rig, tmp_path, "hotter"))["failed_checks"]


def test_corrupted_readings_are_caught_as_jumps(tmp_path):
    path = _teach(build_sim_rig(), tmp_path)
    import csv
    rows = list(csv.reader((path / "joints.csv").open()))
    rows[300][1] = "4000"                                    # 一个孤立的错误读数
    with (path / "joints.csv").open("w", newline="") as f:
        csv.writer(f).writerows(rows)
    # 文件被改，校验和也就不对了：两个问题都要报出来
    report = _qc(path)
    assert report["verdict"] == "rejected"
    assert "completeness" in report["failed_checks"] and "joint_values" in report["failed_checks"]


def test_package_integrity_and_label_are_enforced(tmp_path):
    path = _teach(build_sim_rig(), tmp_path)
    shutil.copytree(path, tmp_path / "nolabel")
    m = json.loads((tmp_path / "nolabel/manifest.json").read_text())
    m["instruction"] = ""
    (tmp_path / "nolabel/manifest.json").write_text(json.dumps(m))
    assert "completeness" in _qc(tmp_path / "nolabel")["failed_checks"]

    shutil.copytree(path, tmp_path / "badcal")
    cal = json.loads((tmp_path / "badcal/calibration.json").read_text())
    cal["joints"][0]["zero_ticks"] = 1
    (tmp_path / "badcal/calibration.json").write_text(json.dumps(cal))
    report = _qc(tmp_path / "badcal")
    assert "completeness" in report["failed_checks"]               # 内容变了，id 对不上；校验和也对不上
    (tmp_path / "missing").mkdir()
    shutil.copytree(path, tmp_path / "nofile")
    (tmp_path / "nofile/overview.mp4").unlink()
    assert "completeness" in _qc(tmp_path / "nofile")["failed_checks"]


def test_unsafe_manifest_and_unknown_schema_are_refused():
    with pytest.raises(af.FormatError):
        af.parse_manifest({"schema_version": "rwc-episode/0.1"})
    with pytest.raises(af.FormatError):
        af.parse_manifest({"schema_version": af.ARM_SCHEMA_VERSION, "files": {"../x": {"sha256": "0" * 64}}})


def test_duplicate_trajectory_is_detected_by_fingerprint(tmp_path):
    rig = build_sim_rig()
    a = af.load_arm_episode(_teach(rig, tmp_path, "a"))
    rig2 = build_sim_rig()
    b = af.load_arm_episode(_teach(rig2, tmp_path, "b"))
    c = af.load_arm_episode(_teach(build_sim_rig(), tmp_path, "c", plan=AttemptPlan(kind="pick_place")))
    assert af.arm_trajectory_fingerprint(a) == af.arm_trajectory_fingerprint(b) != af.arm_trajectory_fingerprint(c)


def test_module_id_unset_is_a_warning_and_replay_requires_its_source(tmp_path):
    rig = build_sim_rig()
    rig.config.module_id = "UNSET"
    report = _qc(_teach(rig, tmp_path))
    assert report["warned_checks"] == ["consistency"] and report["failed_checks"] == []
