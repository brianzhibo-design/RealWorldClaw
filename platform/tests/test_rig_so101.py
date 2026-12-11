"""SO-101 主从遥操作：配置、映射、遥操作采集、保护、成对标定、总线耗时。模拟总线，不需要硬件。"""

from __future__ import annotations

import json

import numpy as np
import pytest

from api.collection import arm_format as af
from api.collection.arm_qc import ArmQCContext, run_arm_qc
from api.collection.export_lerobot_arm import export_lerobot_arm
from rig import calibrate, feetech as ft, protection, teleop
from rig.agent import Director, ScriptedModel, TaskSpec
from rig.config import ProtectionConfig, RigConfig, so101_config
from rig.gripper import ScriptedGripperToggle
from rig.recorder import EpisodeMeta
from rig.session import AttemptPlan, BenchSession, SimOperator, build_sim_rig
from rig.teach import ScriptedButton

pq = pytest.importorskip("pyarrow.parquet")


def _meta(name="e"):
    return EpisodeMeta(name, "t", "把杯子放到右边", {"model_id": "m"}, "op")


def _run(rig, tmp_path, plan=None, name="e", **kw):
    op = SimOperator(rig, [plan or AttemptPlan()])
    return rig.teleop.teleop(tmp_path / name, _meta(name), op.prepare(None, 1), **kw)


# ─── 配置 ────────────────────────────────────────────────


def test_so101_config_has_two_arms_with_different_leader_ratios_and_roundtrips():
    cfg = so101_config()
    assert [j.name for j in cfg.joints] == [j.name for j in cfg.leader.joints]
    assert {j.reduction for j in cfg.joints} == {"1:345"}
    assert len({j.reduction for j in cfg.leader.joints}) >= 3  # 主臂各关节减速比不同
    assert cfg.config_status == "design_value_unverified" and cfg.teleop.enabled and cfg.module_kind == "so101"
    assert cfg.bus.port == "/dev/rwc_arm" and cfg.leader.bus.port == "/dev/rwc_leader"
    back = RigConfig.from_dict(json.loads(json.dumps(cfg.to_dict())))
    assert back.leader.joints[0].reduction == "1:191" and back.teleop.max_step_ticks == cfg.teleop.max_step_ticks
    assert "current_limit_ma" not in back.protection.per_joint["gripper"]          # 夹爪用单独的电流上限
    pc = back.protection
    assert pc.servo_current_limit_for("gripper", "gripper") == pc.gripper_servo_current_limit_ma


def test_calibration_id_does_not_change_for_arm_without_leader():
    from rig.config import default_config

    assert default_config().leader is None and default_config().calibration()["leader"] is None


# ─── 映射 ────────────────────────────────────────────────


def test_mapping_uses_angles_not_ticks_so_leader_ratio_does_not_matter():
    cfg = so101_config()
    lj, fj = cfg.leader.joints[1], cfg.joints[1]
    lj.zero_ticks, fj.zero_ticks = 2000, 2100
    assert teleop.map_leader_to_follower(lj, fj, 2000 + 512) == pytest.approx(2100 + 512)
    lj.invert = True  # 主臂装反：方向由标定的 invert 修正
    assert teleop.map_leader_to_follower(lj, fj, 2000 - 512) == pytest.approx(2100 + 512)
    assert teleop.map_follower_to_leader(lj, fj, 2100 + 512) == pytest.approx(2000 - 512)


def test_gripper_is_mapped_by_stroke_fraction():
    cfg = so101_config()
    lg, fg = cfg.leader.joints[5], cfg.joints[5]
    lg.min_ticks, lg.max_ticks, fg.min_ticks, fg.max_ticks = 1000, 3000, 1500, 2500
    assert teleop.map_leader_to_follower(lg, fg, 1000) == 1500
    assert teleop.map_leader_to_follower(lg, fg, 2000) == 2000
    assert teleop.map_leader_to_follower(lg, fg, 3000) == 2500


# ─── 遥操作采集 ──────────────────────────────────────────


def test_follower_tracks_leader_and_the_action_is_the_leader_position(tmp_path):
    rig = build_sim_rig(so101_config())
    path = _run(rig, tmp_path)
    ep = af.load_arm_episode(path, verify_checksums=True)
    assert ep.issues == [] and ep.manifest.raw["goal_joints"] == ep.manifest.joint_names
    t = ep.tables["joints"]
    for n in ep.manifest.joint_names:
        pos, goal = t.columns[f"{n}_pos"], t.columns[f"{n}_goal"]
        ok = goal >= 0
        assert np.ptp(pos) > 100  # 从臂真的动了
        assert np.abs(pos[ok][5:] - goal[ok][5:]).mean() < 40  # 跟得上主臂（模拟）
    tele = ep.manifest.raw["recording"]["teleop"]
    assert tele["leader_reduction"]["shoulder_pan"] == "1:191" and tele["placeholder_thresholds"] is True
    kinds = [e["kind"] for e in ep.events]
    assert kinds.index("torque_on") < kinds.index("teach_start") < kinds.index("teach_end")


def test_teleop_episode_passes_qc_and_exports_with_the_leader_as_action(tmp_path):
    rig = build_sim_rig(so101_config())
    path = _run(rig, tmp_path)
    ep = af.load_arm_episode(path)
    rep = run_arm_qc(ep, context=ArmQCContext(task_id="t", episode_wall_time=ep.manifest.started_at))
    assert rep["verdict"] in ("passed", "needs_review") and "joint_values" not in rep["failed_checks"]
    export_lerobot_arm(out_dir=tmp_path / "d", episodes=[{"storage_dir": path}], allow_screen_method=True)
    cols = pq.read_table(tmp_path / "d/data/chunk-000/file-000.parquet").to_pydict()
    state, action = np.array(cols["observation.state"]), np.array(cols["action"])
    assert action.shape == state.shape == (len(state), 6)
    assert np.abs(action - state).mean() < 0.1  # 动作是主臂位置，和从臂状态很近但不相同
    assert np.abs(action[:-1] - state[1:]).max() > 0


def test_refuses_to_start_when_leader_and_follower_are_far_apart(tmp_path):
    rig = build_sim_rig(so101_config())
    rig.leader_arm.pos[1] += 800
    btn = ScriptedButton(rig.clock, [rig.clock.now_ns() + int(1e8), rig.clock.now_ns() + int(5e9)])
    with pytest.raises(teleop.TeleopError, match="主从位置差太大"):
        rig.teleop.teleop(tmp_path / "x", _meta("x"), btn)
    assert not any(rig.arm.torque_by_id.values())  # 拒绝时没有给从臂上扭矩


def test_follower_target_is_rate_limited_and_clamped_to_the_follower_limits(tmp_path):
    cfg = so101_config()
    cfg.teleop.max_start_gap_ticks = 4000
    cfg.teleop.soft_start_s = 0.0
    rig = build_sim_rig(cfg)
    rig.leader_arm.start_hand(lambda t: [2048.0 + min(1500.0, max(0.0, t - 1.0) * 500)] * 6)  # 主臂慢慢拉到超出从臂限位
    clock = rig.clock
    btn = ScriptedButton(clock, [clock.now_ns() + int(1e8), clock.now_ns() + int(4e9)])
    path = rig.teleop.teleop(tmp_path / "c", _meta("c"), btn, max_duration_s=30)
    ep = af.load_arm_episode(path)
    t = ep.tables["joints"]
    pos = t.columns["shoulder_pan_pos"]
    assert np.abs(np.diff(pos)).max() <= cfg.teleop.max_step_ticks + 2  # 限速
    assert pos.max() <= cfg.joints[0].max_ticks + 2  # 限在从臂限位内
    assert ep.manifest.raw["recording"]["teleop"]["clamped_samples"] > 0
    assert t.columns["shoulder_pan_goal"].max() > cfg.joints[0].max_ticks  # 动作仍是主臂的实际位置


def test_keyboard_gripper_overrides_the_leader_gripper(tmp_path):
    rig = build_sim_rig(so101_config())
    op = SimOperator(rig, [AttemptPlan()])
    btn = op.prepare(None, 1)
    toggles = ScriptedGripperToggle(rig.clock, [rig.clock.now_ns() + int(2e9)])
    path = rig.teleop.teleop(tmp_path / "g", _meta("g"), btn, gripper=toggles)
    ep = af.load_arm_episode(path)
    assert [e["detail"]["to"] for e in ep.events if e["kind"] == "gripper_toggle"] == ["open"]


def test_dry_run_reads_both_arms_and_never_writes_the_follower():
    rig = build_sim_rig(so101_config())
    rig.leader_arm.start_hand(lambda t: [2048.0 + 100 * t] * 6)
    before = dict(rig.arm.goal)
    rows = teleop.dry_run_table(rig.teleop, rig.clock, duration_s=1.0, step_s=0.2)
    assert len(rows) >= 4 and rows[-1]["shoulder_pan"]["diff"] > rows[0]["shoulder_pan"]["diff"]
    assert rig.arm.goal == before and not any(rig.arm.torque_by_id.values())


# ─── 保护 ────────────────────────────────────────────────


def _states(load_by_id):
    return [ft.ServoState(i, 2048, load, 30, current_raw=5) for i, load in load_by_id.items()]


def test_thresholds_are_per_joint():
    cfg = so101_config()
    cfg.protection.per_joint["wrist_roll"] = {"load_limit_fraction": 0.2, "current_limit_ma": 300.0}
    g = protection.ReplayGuard(cfg.protection, cfg.load_mask, cfg.joints)
    assert g.load_limits[5] == int(0.2 * cfg.load_mask) and g.load_limits[1] == int(0.6 * cfg.load_mask)
    mid = int(0.4 * cfg.load_mask)  # 高于腕滚转的上限、低于别的关节
    trips = [g.check(_states({1: mid, 5: mid})) for _ in range(3)]
    assert trips[:2] == [None, None] and trips[2].cause == "load" and trips[2].detail["joint"] == "wrist_roll"
    assert trips[2].detail["limit"] == int(0.2 * cfg.load_mask)
    assert g.summary()["per_joint"]["wrist_roll"]["servo_current_limit_ma"] == 300.0


def test_per_joint_override_does_not_change_other_joints_in_old_config():
    pc = ProtectionConfig()
    assert pc.load_fraction_for("anything") == 0.6 and pc.servo_current_limit_for("anything") == 1200.0


def test_overload_during_teleop_cuts_follower_torque_and_the_qc_rejects(tmp_path):
    rig = build_sim_rig(so101_config())
    t0 = rig.clock.now_ns()
    rig.arm.obstruct[2] = (t0 + int(3e9), t0 + int(8e9))  # 从臂肩关节被卡住
    path = _run(rig, tmp_path)
    ep = af.load_arm_episode(path)
    trip = ep.manifest.raw["recording"]["protection"]["tripped"]
    assert (
        trip["cause"] == "load" and trip["detail"]["joint"] == "shoulder_lift" and trip["detail"]["torque_off"] is True
    )
    assert not any(rig.arm.torque_by_id.values())
    assert any(e["kind"] == "protection_stop" for e in ep.events)
    rep = run_arm_qc(ep, context=ArmQCContext(task_id="t", episode_wall_time=ep.manifest.started_at))
    assert "protection" in rep["failed_checks"]


def test_soft_stop_ends_the_teleop_episode_and_holds_torque(tmp_path):
    rig = build_sim_rig(so101_config())
    stop = protection.ScriptedStop(rig.clock, rig.clock.now_ns() + int(3e9))
    ep = af.load_arm_episode(_run(rig, tmp_path, soft_stop=stop))
    assert ep.manifest.raw["recording"]["protection"]["tripped"]["cause"] == "soft_stop"
    assert any(e["kind"] == "soft_stop" for e in ep.events) and not any(e["kind"] == "torque_off" for e in ep.events)
    assert all(rig.arm.torque_by_id.values())                       # 扭矩还在，从臂停在原位
    assert ep.manifest.raw["recording"]["protection"]["tripped"]["detail"]["torque_off"] is False


def test_losing_the_leader_ends_the_episode_but_keeps_the_follower_held(tmp_path):
    rig = build_sim_rig(so101_config())
    a = rig.clock.now_ns() + int(3e9)
    rig.leader_bus.transport.outage = lambda t: t >= a
    ep = af.load_arm_episode(_run(rig, tmp_path))
    trip = ep.manifest.raw["recording"]["protection"]["tripped"]
    assert trip["cause"] == "leader_lost" and trip["detail"]["torque_off"] is False
    assert all(rig.arm.torque_by_id.values())  # 保持扭矩，没让从臂掉下去


# ─── 整个会话 ────────────────────────────────────────────


def test_bench_session_runs_on_the_so101_rig_with_retry_and_replay(tmp_path):
    rig = build_sim_rig(so101_config())
    task = TaskSpec("so101-demo", "wipe", "把桌面上的污渍擦干净", duration_s=(4.0, 60.0))
    session = BenchSession(
        rig=rig,
        director=Director(ScriptedModel(), max_attempts=3),
        operator=SimOperator(rig, [AttemptPlan(static=True), AttemptPlan()]),
        store_dir=tmp_path / "s",
        operator_id="op",
    )
    session.measure_sync()
    out = session.run_task(task)
    assert out.accepted and len(out.attempts) == 2 and out.attempts[0].verdict == "rejected"
    assert out.replay is not None and out.replay["aborted"] is None


# ─── 成对标定 ────────────────────────────────────────────


def _pose(cfg, base, delta):
    return {j.name: base + (delta if j.kind != "gripper" else 0) for j in cfg.joints}


def test_pair_calibration_detects_directions_and_applies_to_both_arms(tmp_path):
    cfg = so101_config()
    zero_f = {j.name: 2000 for j in cfg.joints}
    zero_l = {j.name: 2100 for j in cfg.joints}
    pose_f = _pose(cfg, 2000, +340)  # 从臂：正方向刻度增大
    pose_l = {n: 2100 - 340 for n in zero_l}  # 主臂装反：正方向刻度减小
    range_f = {j.name: (500, 3500) for j in cfg.joints}
    range_l = {j.name: (600, 3400) for j in cfg.joints}
    cal = calibrate.build_pair_calibration(cfg, zero_f, zero_l, range_f, range_l, pose_f, pose_l, operator="t")
    by = {j["name"]: j for j in cal["joints"]}
    assert by["elbow_flex"]["follower"]["invert"] is False and by["elbow_flex"]["leader"]["invert"] is True
    assert not any("方向没有" in w for w in cal["warnings"])
    p = tmp_path / "cal.json"
    calibrate.save_calibration(cal, p)
    new = calibrate.apply_any(cfg, calibrate.load_calibration(p))
    assert new.joints[2].zero_ticks == 2000 and new.leader.joints[2].zero_ticks == 2100 and new.leader.joints[2].invert
    assert (new.joints[2].min_ticks, new.joints[2].max_ticks) == (520, 3480)  # 从臂限位 = 实测向内缩
    assert (new.leader.joints[2].min_ticks, new.leader.joints[2].max_ticks) == (600, 3400)
    assert new.joints[5].open_ticks == 3480 and new.joints[5].closed_ticks == 520
    pan = new.joints[0]                         # 肩转：实测行程 500–3500，但 ±60° 是硬限位
    assert pan.hard_limit
    half = round(60 * 4096 / 360)
    assert pan.max_ticks - pan.zero_ticks <= half and pan.zero_ticks - pan.min_ticks <= half
    assert (pan.max_ticks - pan.min_ticks) < 3000 - 1                         # 比实测行程窄，没有被放宽
    # 标定之后：主臂摆在同一个物理姿态，映射给出从臂对应位置
    lj, fj = new.leader.joints[2], new.joints[2]
    assert teleop.map_leader_to_follower(lj, fj, 2100 - 340) == pytest.approx(2000 + 340)
    assert cfg.joints[2].zero_ticks == 2048  # 原配置没被改


def test_pair_calibration_warns_about_inconsistent_poses_and_small_range():
    cfg = so101_config()
    zero = {j.name: 2048 for j in cfg.joints}
    cal = calibrate.build_pair_calibration(
        cfg,
        zero,
        zero,
        {j.name: (2000, 2100) for j in cfg.joints},
        {j.name: (2000, 2100) for j in cfg.joints},
        _pose(cfg, 2048, 400),
        _pose(cfg, 2048, 10),
    )
    text = " ".join(cal["warnings"])
    assert "姿态 B 相差" in text and "80%" in text and "方向没有判断出来" in text


# ─── 总线耗时 ────────────────────────────────────────────


def test_bus_budget_fits_inside_the_50hz_period_with_margin():
    b = teleop.bus_budget(so101_config())
    assert b["total_us"] < 0.5 * b["period_us"] and b["max_rate_hz_estimate"] >= 100


def test_measured_bus_time_in_simulation_stays_inside_the_period(tmp_path):
    rig = build_sim_rig(so101_config())
    ep = af.load_arm_episode(_run(rig, tmp_path))
    rec = ep.manifest.raw["recording"]
    assert rec["loop_overruns"] == 0 and rec["joint_rate_hz_measured"] == pytest.approx(50.0, abs=0.5)


def test_udev_rules_for_the_two_bus_adapters_use_usb_ports():
    from rig import udev

    cfg = so101_config()
    text = udev.render_rules(
        cfg,
        arm_vid_pid=("1a86", "55d3"),
        camera_ports={"wrist": "1-1", "overview": "1-2"},
        arm_port="1-3",
        leader_port="1-4",
    )
    assert 'KERNELS=="1-3", SYMLINK+="rwc_arm"' in text and 'KERNELS=="1-4", SYMLINK+="rwc_leader"' in text
    with pytest.raises(ValueError, match="没填"):
        udev.render_rules(cfg, arm_vid_pid=("1a86", "55d3"), camera_ports={"wrist": "1-1", "overview": "1-2"})


# ─── 夹爪限力与主臂关扭矩（照 LeRobot so_follower / so_leader；地址与数值未在实物上核对）───

def test_gripper_limits_are_written_and_read_back_on_connect():
    from rig import feetech as ft
    rig = build_sim_rig(so101_config())
    g = rig.gripper_limits
    assert g["verified"] and g["servo_id"] == 6
    assert g["written"] == {"max_torque_limit": 500, "protection_current": 250, "overload_torque": 25}
    assert g["read_back"] == g["written"]
    assert rig.transport.regs[(6, ft.ADDR_MAX_TORQUE_LIMIT)] == 500 & 0xFF           # 只写夹爪，别的舵机没动
    assert not any(k[0] != 6 for k in rig.transport.regs)


def test_gripper_limit_readback_mismatch_raises():
    from rig import feetech as ft
    from rig.config import GripperLimitConfig
    rig = build_sim_rig(so101_config())
    real_write = rig.bus.write_register

    def lossy(servo_id, address, data):                                    # 舵机把保护电流写丢了
        real_write(servo_id, address, bytes(len(data)) if address == ft.ADDR_PROTECTION_CURRENT else data)
    rig.bus.write_register = lossy
    with pytest.raises(ft.BusError, match="protection_current"):
        ft.apply_gripper_limits(rig.bus, 6, GripperLimitConfig())


def test_gripper_limits_can_be_switched_off_and_wiper_has_none():
    cfg = so101_config()
    cfg.gripper_limits.enabled = False
    assert build_sim_rig(cfg).gripper_limits is None


def test_teleop_turns_the_leader_torque_off_so_the_operator_can_move_it(tmp_path):
    rig = build_sim_rig(so101_config())
    rig.leader_arm.torque = True                                           # 主臂上一次留着扭矩
    path = _run(rig, tmp_path)
    assert rig.leader_arm.torque is False                                  # 整条录制里主臂都不出力
    ep = af.load_arm_episode(path)
    ev = next(e for e in ep.events if e["kind"] == "leader_torque_off")
    assert ev["detail"] == {"ids": [1, 2, 3, 4, 5, 6]}


def test_gripper_servo_current_limit_is_separate_and_above_the_servos_own_protection():
    cfg = so101_config()
    pc = cfg.protection
    own = cfg.gripper_limits.protection_current * cfg.current_ma_per_lsb          # 舵机自己限流的电流（单位未核实）
    assert pc.servo_current_limit_for("gripper", "gripper") > own                 # 软件上限在舵机自限流之上
    assert pc.servo_current_limit_for("wrist_flex", "joint") == 1200.0            # 其他关节不受影响
    g = protection.ReplayGuard(pc, cfg.load_mask, cfg.joints, current_ma_per_lsb=cfg.current_ma_per_lsb)
    grip_id = next(j.servo_id for j in cfg.joints if j.kind == "gripper")
    assert g.current_limits[grip_id] == pc.gripper_servo_current_limit_ma
    hold = int(own / cfg.current_ma_per_lsb)                                      # 夹住东西、电流停在自限流处
    states = [ft.ServoState(j.servo_id, 2048, 0, 30, current_raw=hold if j.servo_id == grip_id else 5)
              for j in cfg.joints]
    assert all(g.check(states) is None for _ in range(10))                        # 夹持不触发软件保护
    cfg.protection.per_joint["gripper"]["current_limit_ma"] = 900.0               # 单独覆盖仍然可用
    assert cfg.protection.servo_current_limit_for("gripper", "gripper") == 900.0


# ─── 方向位、力传感器、电流、硬限位等保护 ────────────────────────────────

def test_reverse_load_direction_bit_does_not_trip_the_guard():
    cfg = so101_config()
    g = protection.ReplayGuard(cfg.protection, cfg.load_mask, cfg.joints)
    limit = int(0.6 * cfg.load_mask)

    def states(raw):
        return [ft.ServoState(j.servo_id, 2048, raw if j.servo_id == 2 else 0, 30) for j in cfg.joints]
    low_reverse = 0x400 | 300                                   # 反向、幅值 300（远低于阈值）：读数 1324
    assert all(g.check(states(low_reverse)) is None for _ in range(10))
    assert g.max_load == 300
    high_reverse = 0x400 | (limit + 50)                         # 反向、幅值超限：照样要停，数值按去掉方向位后的幅值报
    trips = [g.check(states(high_reverse)) for _ in range(3)]
    detail = trips[2].detail
    assert trips[2].cause == "load" and detail["value"] == limit + 50 and detail["raw"] == high_reverse


def test_teleop_passes_the_total_current_sensor_to_the_guard(tmp_path):
    from rig import sim
    rig = build_sim_rig(so101_config(), with_current=True)
    t = rig.clock.now_ns()
    rig.current.surge = (t + int(2e9), t + int(30e9))
    rig.current.surge_ma = rig.config.protection.current_limit_ma + 1500
    ep = af.load_arm_episode(_run(rig, tmp_path, current=rig.current))
    trip = ep.manifest.raw["recording"]["protection"]["tripped"]
    assert trip["cause"] == "current" and isinstance(rig.current, sim.SimCurrentSensor)


def test_session_hands_the_current_sensor_to_teleop(tmp_path):
    import inspect
    from rig import session
    assert "current=getattr(self.rig, \"current\", None)" in inspect.getsource(session.BenchSession)


def test_so101_rigs_get_the_force_sensor():
    from rig import session
    cfg = so101_config()
    assert cfg.module_kind == "so101" and session.module_has_force(cfg) is False       # 没填 i2c_bus 就没有
    cfg.force.enabled, cfg.force.i2c_bus = True, "/dev/i2c-x"
    assert session.module_has_force(cfg)
    cfg.module_kind = "wiper"
    assert not session.module_has_force(cfg)


def test_losing_the_follower_ends_the_episode_and_stops_writing_targets(tmp_path):
    rig = build_sim_rig(so101_config())
    a = rig.clock.now_ns() + int(3e9)                          # 断电急停后，从臂总线没有任何应答（从示教开始 3 s 起）
    writes = []
    real = rig.bus.write_positions
    rig.bus.write_positions = lambda targets: (writes.append(rig.clock.now_ns()), real(targets))
    ep = af.load_arm_episode(_run(rig, tmp_path, AttemptPlan(bus_outage_s=(3.0, 60.0))))
    trip = ep.manifest.raw["recording"]["protection"]["tripped"]
    assert trip["cause"] == "follower_lost"
    assert max(writes) < a + int(0.5e9)                        # 最多再写一小会儿（10 个周期以内），之后不写了
    assert ep.manifest.duration_s < 5.0                        # 提前结束，没有跑完整段


def test_so101_shoulder_pan_defaults_to_plus_minus_60():
    j = so101_config().joints[0]
    assert j.name == "shoulder_pan"
    assert j.limit_deg == [-60, 60] or tuple(j.limit_deg) == (-60, 60)


def test_ina226_read_command_prints_current_and_voltage(capsys):
    from cli import rig_cli

    class Fake:
        vals = iter([100.0, None, 300.0])

        def poll_ma(self):
            return next(self.vals)

        def bus_voltage_v(self):
            return 12.0
    args = type("A", (), {"config": None, "i2c_bus": None, "address": None, "shunt_ohm": None,
                          "samples": 3, "interval": 0.0})()
    assert rig_cli._ina226_read(args, sensor=Fake(), sleep=lambda s: None) == 0
    out = capsys.readouterr().out
    assert "100.0" in out and "12.00 V" in out and "读不到" in out and "共 2/3 次读到" in out and "平均 200.0" in out
    args.samples = 1
    Fake.vals = iter([None])
    assert rig_cli._ina226_read(args, sensor=Fake(), sleep=lambda s: None) == 1
    args.samples = 1
    assert rig_cli._ina226_read(args, sleep=lambda s: None) == 2          # 没给设备也没配置，提示后返回 2
