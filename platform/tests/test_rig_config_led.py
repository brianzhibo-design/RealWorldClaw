"""设计配置、可换模块、分关节扭矩、力传感器读数通路、LED 绝对基准。都不需要硬件。"""

from __future__ import annotations

import json

import numpy as np
import pytest

from api.collection import arm_format as af
from api.collection.arm_qc import ArmQCContext, run_arm_qc
from api.collection.export_lerobot_arm import export_lerobot_arm
from rig import feetech as ft
from rig import force as fc
from rig import led_reference as led
from rig import sim
from rig import screen_clock as sc
from rig.clock import SimClock
from rig.config import RigConfig, design_config, load_config, save_config
from rig.recorder import EpisodeMeta
from rig.session import AttemptPlan, SimOperator, build_sim_rig

pq = pytest.importorskip("pyarrow.parquet")


def _wall():
    return "2026-12-10T10:00:00Z"


# ─── 设计配置 ────────────────────────────────────────────

def test_design_config_carries_the_design_values_and_says_they_are_unverified():
    c = design_config()
    assert c.config_status == "design_value_unverified" and "设计值" in c.config_source
    assert [(j.name, j.servo_id) for j in c.joints] == [("s1", 1), ("s2", 2), ("s3", 3), ("s4", 4), ("s5", 5),
                                                         ("gripper", 6)]
    assert [j.model for j in c.joints] == ["STS3250", "ST3215", "STS3250", "ST3215", "ST3215", "ST3215"]
    assert c.joints[1].reduction == "1:345" and c.joints[0].reduction is None       # STS3250 的减速比没读到
    assert c.joints[5].optional and c.joints[5].stroke_mm == 56.0 and not c.joints[5].teach_torque_off
    assert c.bus.port == "/dev/rwc_arm" and c.bus.baudrate == 1_000_000 and c.sample_hz == 50.0
    assert [(x.name, x.device, x.fourcc, x.width, x.height, x.fps) for x in c.cameras] == [
        ("wrist", "/dev/rwc_cam_wrist", "MJPG", 640, 480, 30), ("overview", "/dev/rwc_cam_scene", "MJPG", 640, 480, 30)]
    assert c.primary_camera().name == "wrist"
    f = c.force
    assert (f.i2c_bus, f.i2c_address, f.i2c_speed_hz, f.adc_rate_sps, f.pga_gain, f.rate_hz) == (
        "/dev/i2c-1", 0x2A, 50_000, 80, 128, 80.0)


def test_soft_limits_in_degrees_become_ticks_around_the_placeholder_zero():
    c = design_config()
    s1, s2 = c.joints[0], c.joints[1]
    assert (s1.min_ticks, s1.max_ticks) == (2048 - round(30 * 4096 / 360), 2048 + round(120 * 4096 / 360))
    assert (s2.min_ticks, s2.max_ticks) == (2048 - round(20 * 4096 / 360), 2048 + round(10 * 4096 / 360))
    s1.zero_ticks = 2500                                  # 标定后零位改了：重算
    s1.apply_limit_deg()
    assert s1.min_ticks == 2500 - round(30 * 4096 / 360)
    s1.invert = True
    s1.apply_limit_deg()
    assert (s1.min_ticks, s1.max_ticks) == (2500 - round(120 * 4096 / 360), 2500 + round(30 * 4096 / 360))


def test_design_config_roundtrips_through_the_file_and_the_cli(tmp_path):
    from cli.rig_cli import main
    assert main(["write-config", str(tmp_path / "rig.json")]) == 0
    loaded = load_config(tmp_path / "rig.json")
    assert loaded.to_dict() == design_config().to_dict()
    assert RigConfig.from_dict(json.loads((tmp_path / "rig.json").read_text())).joints[0].limit_deg == [-30, 120]
    save_config(loaded, tmp_path / "again.json")
    again = load_config(tmp_path / "again.json")
    assert again.calibration()["calibration_id"] == loaded.calibration()["calibration_id"]


# ─── 可换模块 ────────────────────────────────────────────

def _bus_with(ids, cfg=None):
    cfg = cfg or design_config()
    clock = SimClock()
    arm = sim.SimArm(clock, ids)
    bus = ft.open_bus(cfg, sim.SimArmTransport(arm))
    return cfg, clock, arm, bus


def test_ping_and_module_detection_gripper_vs_wiper():
    cfg, _, _, bus = _bus_with([1, 2, 3, 4, 5, 6])
    assert all(bus.ping(i) for i in range(1, 7)) and not bus.ping(9)
    g = cfg.without_optional({i for i in range(1, 7) if bus.ping(i)})
    assert g.module_kind == "gripper" and len(g.joints) == 6

    cfg2, _, _, bus2 = _bus_with([1, 2, 3, 4, 5])                    # 擦拭模块：总线上只有 1–5
    present = {j.servo_id for j in cfg2.joints if bus2.ping(j.servo_id)}
    w = cfg2.without_optional(present)
    assert w.module_kind == "wiper" and w.joint_names() == ["s1", "s2", "s3", "s4", "s5"]
    assert w.calibration()["calibration_id"] != cfg2.calibration()["calibration_id"]
    assert cfg2.module_kind == "gripper"                              # 原配置不被改动
    with pytest.raises(ValueError, match="必需的关节"):
        cfg2.without_optional({1, 2, 3})


def test_wiper_module_records_five_joints(tmp_path):
    cfg = design_config().without_optional({1, 2, 3, 4, 5})
    rig = build_sim_rig(cfg)
    rig.arm.start_hand(sim.wipe_motion(5))
    path = rig.recorder.record(tmp_path / "w", EpisodeMeta("w", "t", "擦", {"model_id": "m"}, "op"), duration_s=3)
    ep = af.load_arm_episode(path, verify_checksums=True)
    assert ep.manifest.joint_names == ["s1", "s2", "s3", "s4", "s5"] and ep.manifest.raw["module_kind"] == "wiper"


# ─── 示教：夹爪保持扭矩 ───────────────────────────────────

def test_teach_releases_s1_to_s5_and_keeps_the_gripper_torque_on(tmp_path):
    rig = build_sim_rig(design_config())
    op = SimOperator(rig, [AttemptPlan()])
    rig.teach.teach(tmp_path / "t", EpisodeMeta("t", "task", "i", {"model_id": "m"}, "op"), op.prepare(None, 1))
    log = rig.transport.torque_log
    assert [t for _, t in log[:6]] == [True] + [False] * 5            # 先把夹爪锁在当前位置，再放开 S1–S5
    assert [t for _, t in log[-5:]] == [True] * 5 and rig.arm.torque is True
    ep = af.load_arm_episode(tmp_path / "t")
    off = next(e for e in ep.events if e["kind"] == "torque_off")
    assert off["detail"] == {"ids": [1, 2, 3, 4, 5], "held": [6]}


def test_design_limits_clamp_the_replay(tmp_path):
    rig = build_sim_rig(design_config())
    op = SimOperator(rig, [AttemptPlan(kind="pick_place")])
    taught = af.load_arm_episode(rig.teach.teach(tmp_path / "t", EpisodeMeta("t", "task", "i", {"model_id": "m"}, "op"),
                                                 op.prepare(None, 1)))
    res = rig.teach.replay(tmp_path / "r", EpisodeMeta("r", "task", "i", {"model_id": "m"}, "op"), taught)
    rep = af.load_arm_episode(res.path)
    j2 = rig.config.joints[1]                                          # S2 的限位只有 −20°～+10°
    pos = rep.tables["joints"].columns["s2_pos"][60:]           # 开头 1 秒是从示教结束位置走进限位的过程
    assert pos.min() >= j2.min_ticks - 2 and pos.max() <= j2.max_ticks + 2


# ─── 力传感器 NAU7802 ────────────────────────────────────

class FakeI2C:
    def __init__(self, raws=(), present=True):
        self.regs = {fc.REG_PU_CTRL: 0, fc.REG_CTRL1: 0, fc.REG_CTRL2: 0}
        self.raws, self.present, self.writes = list(raws), present, []

    def write_reg(self, reg, data):
        if not self.present:
            raise OSError("NACK")
        self.writes.append((reg, bytes(data)))
        self.regs[reg] = data[0]

    def read_reg(self, reg, n=1):
        if not self.present:
            raise OSError("NACK")
        if reg == fc.REG_PU_CTRL:
            return bytes([fc.PU_CR if self.raws else 0])
        if reg == fc.REG_ADCO_B2:
            v = self.raws.pop(0) & 0xFFFFFF
            return bytes([(v >> 16) & 255, (v >> 8) & 255, v & 255])
        return bytes([self.regs.get(reg, 0)])


def test_nau7802_decodes_signed_24_bit_samples_and_scales_them():
    assert fc.signed24(bytes([0x7F, 0xFF, 0xFF])) == 8388607 and fc.signed24(bytes([0xFF, 0xFF, 0xFE])) == -2
    i2c = FakeI2C([1000, -500 & 0xFFFFFF])
    s = fc.Nau7802Sensor(i2c, SimClock(), zero_raw=100.0, scale_n_per_count=0.01)
    a, b = s.read_once(), s.read_once()
    assert (a.raw, round(a.force_n, 3)) == (1000, 9.0) and b.raw == -500 and round(b.force_n, 3) == -6.0
    assert s.read_once() is None                                       # 没有新转换：不是错误
    s2 = fc.Nau7802Sensor(FakeI2C(), SimClock())
    s2.start()
    s2.stop()
    assert (fc.REG_CTRL1, bytes([7])) in s2.i2c.writes and (fc.REG_CTRL2, bytes([3 << 4])) in s2.i2c.writes
    with pytest.raises(ValueError):
        fc.Nau7802Sensor(FakeI2C(), SimClock(), rate_sps=77)


def test_unplugged_gripper_means_no_force_channel_not_a_crash(tmp_path):
    s = fc.Nau7802Sensor(FakeI2C(present=False), SimClock())
    s.start()
    assert s.present is False and s.poll(0) == []
    s2 = fc.Nau7802Sensor(FakeI2C([5]), SimClock())
    s2.i2c.present = False
    for _ in range(3):
        assert s2.read_once() is None
    assert s2.present is False
    rig = build_sim_rig()
    rig.force = s                                                      # 带着“无模块”的传感器录一条
    rig.recorder.force = s
    rig.arm.start_hand(sim.wipe_motion(6))
    ep = af.load_arm_episode(rig.recorder.record(tmp_path / "e", EpisodeMeta("e", "t", "i", {}, "o"), duration_s=2))
    assert "force" not in ep.tables and "force" not in ep.manifest.raw["streams"]


def test_force_calibration_fit_and_per_gripper_file(tmp_path):
    zero, scale = 8000.0, 2.5e-4
    pts = [(m, zero + m * 9.80665e-3 / scale) for m in (50, 100, 200)]
    assert fc.fit_scale(pts, zero) == pytest.approx(scale, rel=1e-9)
    with pytest.raises(ValueError):
        fc.fit_scale([(50, zero)], zero)
    f = tmp_path / "force_cal.json"
    fc.save_calibration(f, "grip-A", zero, scale, pts)
    fc.save_calibration(f, "grip-B", 1.0, 2.0, [])
    assert fc.load_calibration(f, "grip-A")["scale_n_per_count"] == scale and fc.load_calibration(f, "grip-C") is None


# ─── LED 绝对基准 ────────────────────────────────────────

def _led_sync(rig, **kw):
    board = led.SimLedBoard(rig.clock)
    cams = rig.fresh_cameras()
    for c in cams.values():
        c.scene = board.value_at
    return led.measure_sync_led(cams, rig.clock, board, wall_time=_wall, **kw)


@pytest.mark.parametrize("wrist, overview", [(0.0, 0.0), (3.4, 9.0), (1.0, 12.5)])
def test_led_reference_recovers_the_camera_timestamp_bias(wrist, overview):
    rig = build_sim_rig(camera_defects={"wrist": sim.SimCameraDefects(bias_ms=wrist, jitter_ms=0.3),
                                        "overview": sim.SimCameraDefects(bias_ms=overview, jitter_ms=0.3)})
    r = _led_sync(rig, setup={"exposure": "short-fixed"})
    assert r["method"] == "led_reference" and r["absolute"] and r["usable"]
    assert r["cameras"]["wrist"]["offset_ms"] == pytest.approx(wrist, abs=0.4)
    assert r["cameras"]["overview"]["offset_ms"] == pytest.approx(overview, abs=0.4)
    assert r["inter_camera_ms"] == pytest.approx(abs(overview - wrist), abs=0.5)
    u = r["uncertainty_ms"]
    assert u["led_latency_bound_is_assumed"] and u["hold_quantization"] == 2.5
    assert u["gpio_write"] == pytest.approx(0.06)
    lo, hi = u["bias_range_ms"]["wrist"]
    assert lo <= wrist <= hi and r["setup"] == {"exposure": "short-fixed"}


def test_led_does_not_include_screen_latency_unlike_the_screen_method():
    """同样 10 ms 的屏幕显示延迟：屏幕法多算 10 ms；LED 法不受它影响。"""
    defects = {c: sim.SimCameraDefects(bias_ms=3.0, display_latency_ms=10.0) for c in ("wrist", "overview")}
    rig = build_sim_rig(camera_defects=defects)
    from rig.sync_probe import measure_sync
    screen = measure_sync(rig.fresh_cameras(), rig.clock, wall_time=_wall)
    assert screen["cameras"]["wrist"]["offset_ms"] == pytest.approx(13.0, abs=0.7)
    assert _led_sync(rig)["cameras"]["wrist"]["offset_ms"] == pytest.approx(3.0, abs=0.4)


def test_led_measure_reports_nothing_when_the_leds_are_not_seen():
    rig = build_sim_rig(camera_defects={"wrist": sim.SimCameraDefects(bias_ms=3, screen_visible=False),
                                        "overview": sim.SimCameraDefects(bias_ms=3)})
    r = _led_sync(rig)
    assert r["cameras"]["wrist"]["offset_ms"] is None and r["usable"] is False
    assert r["cameras"]["wrist"]["frames_decoded"] == 0


def test_gpio_board_sets_the_pattern_and_refuses_the_wrong_channel_count():
    class Out:
        def __init__(self):
            self.state = None

        def on(self):
            self.state = 1

        def off(self):
            self.state = 0
    outs = [Out() for _ in range(sc.N_CELLS)]
    b = led.GpioLedBoard(outs)
    b.set_value(123456)
    assert [o.state * 255 for o in outs] == sc.encode_cells(123456)
    b.off()
    assert all(o.state == 0 for o in outs)
    with pytest.raises(ValueError):
        led.GpioLedBoard(outs[:10])


def _episode_with(rig, sync, tmp_path, name="e"):
    op = SimOperator(rig, [AttemptPlan()])
    meta = EpisodeMeta(name, "task", "i", {"model_id": "m"}, "op", sync_measured=sync)
    return rig.teach.teach(tmp_path / name, meta, op.prepare(None, 1))


def _qc(path):
    return run_arm_qc(af.load_arm_episode(path), context=ArmQCContext(task_id="task", episode_wall_time=_wall()))


@pytest.mark.parametrize("bias, verdict", [(2.0, "passed"), (6.0, "needs_review"), (11.0, "rejected")])
def test_absolute_offset_with_led_enters_the_verdict(tmp_path, bias, verdict):
    defects = {c: sim.SimCameraDefects(bias_ms=bias, jitter_ms=0.2) for c in ("wrist", "overview")}
    rig = build_sim_rig(camera_defects=defects)
    rig.recorder.wall_time = _wall
    sync = _led_sync(rig)
    report = _qc(_episode_with(rig, sync, tmp_path))
    chk = next(c for c in report["checks"] if c["id"] == "sync")
    assert chk["status"] == {"passed": "pass", "needs_review": "warn", "rejected": "fail"}[verdict]
    assert chk["measured"]["absolute"] and chk["measured"]["joint_timestamp_bound_ms"] > 0
    assert chk["measured"]["camera_to_joint_abs_ms"] > bias - 0.5            # 关节时间戳的不确定度也加进来了
    assert "LED" in chk["message"] or verdict == "passed"


def test_export_corrects_only_with_the_absolute_reference(tmp_path):
    defects = {c: sim.SimCameraDefects(bias_ms=14.0) for c in ("wrist", "overview")}
    rig = build_sim_rig(camera_defects=defects)
    rig.recorder.wall_time = _wall
    p_led = _episode_with(rig, _led_sync(rig), tmp_path, "led")
    from rig.sync_probe import measure_sync
    p_scr = _episode_with(rig, measure_sync(rig.fresh_cameras(), rig.clock, wall_time=_wall), tmp_path, "scr")
    export_lerobot_arm(out_dir=tmp_path / "d1", episodes=[{"storage_dir": p_led}])
    export_lerobot_arm(out_dir=tmp_path / "d2", episodes=[{"storage_dir": p_scr}])
    a = json.loads((tmp_path / "d1/meta/rwc/episodes_provenance.jsonl").read_text())
    b = json.loads((tmp_path / "d2/meta/rwc/episodes_provenance.jsonl").read_text())
    assert a["sync_method"] == "led_reference" and a["sync_correction_applied_ms"] == pytest.approx(14.0, abs=0.5)
    assert b["sync_method"] == "screen_ms_clock" and b["sync_correction_applied_ms"] is None


def test_merge_keeps_the_screen_result_only_as_a_cross_check():
    rig = build_sim_rig()
    from rig.sync_probe import measure_sync
    screen = measure_sync(rig.fresh_cameras(), rig.clock, wall_time=_wall)
    merged = led.merge_sync(_led_sync(rig), screen)
    assert merged["method"] == "led_reference" and merged["screen_cross_check"]["method"] == "screen_ms_clock"
    assert np.isfinite(merged["screen_cross_check"]["max_abs_offset_ms"])
