"""舵机电流列、单舵机电流保护、示教时夹爪开合（斜坡、命令入 action、重放按命令）。不需要硬件。"""

from __future__ import annotations

import csv
import io
import json

import numpy as np
import pytest

from api.collection import arm_format as af
from api.collection.arm_qc import ArmQCContext, run_arm_qc
from api.collection.episode_format import sha256_file
from api.collection.export_lerobot_arm import export_lerobot_arm
from rig import feetech as ft
from rig import gripper as gp
from rig import protection, sim
from rig.clock import SimClock
from rig.config import JointConfig, ProtectionConfig, default_config, design_config
from rig.console import StdinCommands
from rig.recorder import EpisodeMeta
from rig.session import AttemptPlan, SimOperator, build_sim_rig

pq = pytest.importorskip("pyarrow.parquet")


def _wall():
    return "2026-12-10T10:00:00Z"


def _teach(rig, tmp_path, name="t", plan=None):
    op = SimOperator(rig, [plan or AttemptPlan(kind="pick_place")])
    button = op.prepare(None, 1)
    meta = EpisodeMeta(name, "task", "i", {"model_id": "m"}, "op")
    return rig.teach.teach(tmp_path / name, meta, button, gripper=op.gripper)


# ─── 舵机电流 ────────────────────────────────────────────

def test_state_block_carries_the_current_register():
    cfg = default_config()
    clock = SimClock()
    arm = sim.SimArm(clock, [j.servo_id for j in cfg.joints])
    arm.load_raw = {sid: 100 for sid in arm.ids}
    bus = ft.open_bus(cfg, sim.SimArmTransport(arm))
    states = bus.read_states()
    assert ft.STATE_BLOCK_LEN == 15 and ft.ADDR_PRESENT_CURRENT == 69
    assert all(s.current_raw == int(100 * 0.9) + 12 for s in states)
    assert ft.build_read(1, ft.ADDR_PRESENT_POSITION, ft.STATE_BLOCK_LEN)[5:7] == bytes([56, 15])


def test_bus_time_at_50hz_stays_well_inside_the_period(tmp_path):
    """读 6 个舵机（含电流）的总线耗时（**模拟的传输时间，不是实测**）远小于 20 ms 的周期。"""
    rig = build_sim_rig(design_config())
    rig.arm.start_hand(sim.wipe_motion(6))
    path = rig.recorder.record(tmp_path / "e", EpisodeMeta("e", "t", "i", {}, "o"), duration_s=4)
    rec = af.load_arm_episode(path).manifest.recording
    assert rec["bus_read_us"]["p95"] < 3000 and rec["loop_overruns"] == 0
    assert rec["joint_rate_hz_measured"] == pytest.approx(50.0, abs=0.5)


def test_episode_has_current_columns_and_the_unit_is_marked_unverified(tmp_path):
    rig = build_sim_rig()
    rig.arm.start_hand(sim.wipe_motion(6))
    path = rig.recorder.record(tmp_path / "e", EpisodeMeta("e", "t", "i", {"model_id": "m"}, "o"), duration_s=2)
    ep = af.load_arm_episode(path, verify_checksums=True)
    assert ep.issues == [] and all(af.current_column(n) in ep.tables["joints"].columns for n in ep.manifest.joint_names)
    assert ep.manifest.raw["current_unit"] == {"ma_per_lsb": 6.5, "verified": False}
    assert ep.calibration["current"] == {"register": 69, "ma_per_lsb": 6.5, "verified": False}


def test_old_packages_without_current_columns_still_load_and_export(tmp_path):
    rig = build_sim_rig()
    rig.arm.start_hand(sim.wipe_motion(6))
    path = rig.recorder.record(tmp_path / "e", EpisodeMeta("e", "t", "擦", {"model_id": "m"}, "o"), duration_s=5)
    rows = list(csv.reader((path / "joints.csv").open()))
    keep = [i for i, h in enumerate(rows[0]) if not h.endswith("_cur")]
    with (path / "joints.csv").open("w", newline="") as f:
        csv.writer(f).writerows([[r[i] for i in keep] for r in rows])
    m = json.loads((path / "manifest.json").read_text())
    m["files"]["joints.csv"] = {"sha256": sha256_file(path / "joints.csv"),
                                "size_bytes": (path / "joints.csv").stat().st_size}
    (path / "manifest.json").write_text(json.dumps(m))
    assert af.load_arm_episode(path, verify_checksums=True).issues == []
    export_lerobot_arm(out_dir=tmp_path / "d", episodes=[{"storage_dir": path}])
    feats = json.loads((tmp_path / "d/meta/info.json").read_text())["features"]
    assert "observation.joint_current" not in feats


def test_export_includes_joint_current(tmp_path):
    rig = build_sim_rig()
    rig.arm.start_hand(sim.wipe_motion(6))
    path = rig.recorder.record(tmp_path / "e", EpisodeMeta("e", "t", "擦", {"model_id": "m"}, "o"), duration_s=5)
    export_lerobot_arm(out_dir=tmp_path / "d", episodes=[{"storage_dir": path}])
    f = json.loads((tmp_path / "d/meta/info.json").read_text())["features"]["observation.joint_current"]
    assert f["shape"] == [6] and f["dtype"] == "float32"
    cols = pq.read_table(tmp_path / "d/data/chunk-000/file-000.parquet").to_pydict()
    assert np.array(cols["observation.joint_current"]).shape[1] == 6


def _states(cur_raw, load=0):
    return [ft.ServoState(i + 1, 2048, load, 30, current_raw=cur_raw if i == 2 else 5) for i in range(6)]


def test_per_servo_current_limit_trips_after_consecutive_samples():
    cfg = default_config()
    g = protection.ReplayGuard(cfg.protection, cfg.load_mask, cfg.joints, current_ma_per_lsb=6.5)
    over = int(cfg.protection.servo_current_limit_ma / 6.5) + 10
    assert g.check(_states(over)) is None and g.check(_states(over)) is None
    assert g.check(_states(5)) is None                                 # 中间正常一次，清零
    assert g.check(_states(over)) is None and g.check(_states(over)) is None
    trip = g.check(_states(over))
    assert trip.cause == "servo_current" and trip.detail["joint"] == "s3"
    assert trip.detail["limit_ma"] == 1200.0 and trip.detail["value_ma"] == pytest.approx(over * 6.5, abs=0.1)
    loose = ProtectionConfig(servo_current_limit_ma=5000.0)
    g2 = protection.ReplayGuard(loose, cfg.load_mask, cfg.joints)
    assert all(g2.check(_states(over)) is None for _ in range(5))
    assert g.summary()["servo_current_limit_ma"] == 1200.0 and g.summary()["current_unit_verified"] is False


def test_servo_current_stop_is_reported_by_the_qc():
    from api.collection.arm_qc import _check_protection

    class Ep:
        events = [{"kind": "protection_stop", "detail": {"cause": "servo_current", "joint": "s3"}}]
    chk = _check_protection(Ep())
    assert chk.status == "fail" and "单个舵机电流" in chk.message


# ─── 夹爪开合 ────────────────────────────────────────────

def test_gripper_ramps_toward_the_target_and_commands_are_recorded(tmp_path):
    rig = build_sim_rig(design_config())
    ep = af.load_arm_episode(_teach(rig, tmp_path), verify_checksums=True)
    tb = ep.tables["joints"]
    goal, pos = tb.columns["gripper_goal"], tb.columns["gripper_pos"]
    assert ep.manifest.raw["goal_joints"] == ["gripper"] and "s1_goal" not in tb.columns
    assert (goal >= 0).all()                                                    # 每个采样都有命令
    ramp = design_config().joints[5].ramp_ticks_s
    assert np.abs(np.diff(goal)).max() <= ramp / 50.0 + 1                        # 每个采样走的步长不超过斜坡
    assert goal.max() == 2600 and goal.min() == 1700                             # 开、合都走到位
    assert pos.max() - pos.min() > 800                                           # 夹爪真的在动，不再是常数
    toggles = [e for e in ep.events if e["kind"] == "gripper_toggle"]
    # 示教开始时模拟的人手把夹爪放在“开”的位置，所以第一次按键是合
    assert [e["detail"]["to"] for e in toggles] == ["closed", "open", "closed"]
    assert [e["detail"]["target_ticks"] for e in toggles] == [1700, 2600, 1700]


def test_without_a_gripper_input_the_gripper_just_holds(tmp_path):
    rig = build_sim_rig(design_config())
    op = SimOperator(rig, [AttemptPlan()])
    path = rig.teach.teach(tmp_path / "t", EpisodeMeta("t", "task", "i", {"model_id": "m"}, "op"), op.prepare(None, 1))
    ep = af.load_arm_episode(path)
    assert "gripper_goal" not in ep.tables["joints"].columns
    assert np.ptp(ep.tables["joints"].columns["gripper_pos"]) < 3


def test_pick_place_episode_passes_qc_now_that_the_gripper_moves(tmp_path):
    rig = build_sim_rig(design_config())
    rig.recorder.wall_time = _wall
    ep = af.load_arm_episode(_teach(rig, tmp_path))
    rep = run_arm_qc(ep, context=ArmQCContext(task_id="task", episode_wall_time=_wall()))
    assert "joint_values" not in rep["failed_checks"] and "completeness" not in rep["failed_checks"]


def test_replay_moves_the_gripper_by_the_recorded_commands(tmp_path):
    rig = build_sim_rig(design_config())
    taught = af.load_arm_episode(_teach(rig, tmp_path))
    res = rig.teach.replay(tmp_path / "r", EpisodeMeta("r", "task", "i", {"model_id": "m"}, "op"), taught)
    rep = af.load_arm_episode(res.path, verify_checksums=True)
    assert res.aborted is None
    pos = rep.tables["joints"].columns["gripper_pos"]
    assert pos.max() >= 2600 - 80 and pos.min() <= 1700 + 80
    assert set(rep.manifest.raw["goal_joints"]) == set(rep.manifest.joint_names)       # 重放时每个关节的命令都记了
    assert res.rms_error_ticks["gripper"] < 120


def test_export_uses_the_gripper_command_as_its_action(tmp_path):
    rig = build_sim_rig(design_config())
    rig.recorder.wall_time = _wall
    path = _teach(rig, tmp_path)
    export_lerobot_arm(out_dir=tmp_path / "d", episodes=[{"storage_dir": path}])
    cols = pq.read_table(tmp_path / "d/data/chunk-000/file-000.parquet").to_pydict()
    state, action = np.array(cols["observation.state"]), np.array(cols["action"])
    j = design_config().joints[5]
    top = (2600 - j.zero_ticks) * 2 * np.pi / 4096
    assert action[:, 5].max() == pytest.approx(top, abs=1e-3)                  # 命令走到了“开”的刻度
    assert np.abs(action[:, 5] - np.concatenate([state[1:, 5], state[-1:, 5]])).max() > 0.02   # 不是下一帧位置
    assert np.allclose(action[:-1, :5], state[1:, :5], atol=1e-6)               # 其余关节仍是下一帧位置
    prov = json.loads((tmp_path / "d/meta/rwc/episodes_provenance.jsonl").read_text())
    assert prov["command_joints"] == ["gripper"]


def test_external_button_gives_one_toggle_per_press_with_debounce():
    clock = SimClock()
    levels = iter([False, True, True, False, True, False, True])
    btn = gp.ExternalButton(lambda: next(levels), clock, debounce_ms=30)
    seen = []
    for _ in range(7):
        seen.append(btn.consume_toggle())
        clock.advance_ns(int(10e6))                                           # 每次读隔 10 ms
    # 第 2 次读上升沿触发；第 5 次读（距上次 30 ms）也算；第 7 次读（距上次 20 ms）被去抖挡掉
    assert seen == [False, True, False, False, True, False, False]


def test_controller_needs_configured_open_and_closed_ticks():
    j = JointConfig("gripper", 6, kind="gripper", teach_torque_off=False)
    with pytest.raises(ValueError):
        gp.GripperController(j, None, SimClock(), None, None, start_ticks=2000)


def test_terminal_commands_are_dispatched_to_the_three_sources():
    c = StdinCommands(io.StringIO(""))
    for line in ("\n", "g\n", "G\n", "s\n", "x\n"):
        c.dispatch(line)
    assert c.consume_press() and not c.consume_press()
    assert c.consume_toggle() and c.consume_toggle() and not c.consume_toggle()
    assert c.soft_stop.is_set() and c.soft_stop.reason == "stdin"
