"""台架底层：舵机总线协议、屏幕毫秒时钟、配置与标定。不需要硬件。"""

from __future__ import annotations

import importlib.util

import numpy as np
import pytest

from rig import feetech as ft
from rig import screen_clock as sc
from rig import sim
from rig.clock import SimClock
from rig.config import default_config


def _bus(**transport_kwargs):
    cfg = default_config()
    clock = SimClock()
    arm = sim.SimArm(clock, [j.servo_id for j in cfg.joints])
    transport = sim.SimArmTransport(arm, **transport_kwargs)
    return cfg, clock, arm, transport, ft.open_bus(cfg, transport)


# ─── 协议 ────────────────────────────────────────────────

def test_packet_encoding_matches_sdk_convention():
    # 官方 SDK 的约定：FF FF ID LEN INST ... CHECKSUM，校验和 = ~(ID+LEN+INST+参数) & 0xFF
    assert ft.build_packet(1, ft.INST_PING) == bytes([0xFF, 0xFF, 0x01, 0x02, 0x01, 0xFB])
    read = ft.build_read(3, ft.ADDR_PRESENT_POSITION, 8)
    assert read[:5] == bytes([0xFF, 0xFF, 3, 4, ft.INST_READ]) and read[5:7] == bytes([56, 8])
    assert ft.checksum(read[2:-1]) == read[-1]
    sync = ft.build_sync_read([1, 2, 3], 56, 8)
    assert sync[2] == ft.BROADCAST_ID and sync[4] == ft.INST_SYNC_READ and sync[3] == len(sync) - 4


def test_status_parsing_rejects_damage():
    good = ft.build_packet(2, 0, bytes([1, 2, 3]))
    assert ft.parse_status(good) == (2, 0, bytes([1, 2, 3]))
    for bad in (good[:-1] + bytes([good[-1] ^ 1]), b"\x00\x00" + good[2:], good[:-2], b""):
        with pytest.raises(ft.BusError):
            ft.parse_status(bad)


@pytest.mark.parametrize("sync", [True, False])
def test_bus_reads_all_joints_over_the_wire_protocol(sync):
    cfg, clock, arm, transport, bus = _bus()
    bus.use_sync_read = sync
    arm.pos = {sid: 1000.0 + 100 * i for i, sid in enumerate(arm.ids)}
    states = bus.read_states()
    assert [s.servo_id for s in states] == [1, 2, 3, 4, 5, 6]
    assert [s.position for s in states] == [1000, 1100, 1200, 1300, 1400, 1500]
    assert all(30 <= s.temperature_c <= 32 for s in states)
    assert bus.error_count == 0


def test_bus_time_cost_advances_the_shared_clock():
    _, clock, _, _, bus = _bus()
    t0 = clock.now_ns()
    bus.read_states()
    assert 200_000 < clock.now_ns() - t0 < 5_000_000      # 模拟传输：1 Mbps、几百微秒到毫秒级


def test_bus_outage_and_corruption_are_counted_not_hidden():
    _, clock, _, transport, bus = _bus(outage=lambda t: True)
    assert bus.read_states() == [] and bus.error_count >= 1
    _, _, _, _, bus2 = _bus(corrupt_every=3)
    states = bus2.read_states()
    assert len(states) < 6 and bus2.error_count >= 1


def test_torque_and_goal_writes_drive_the_arm():
    _, clock, arm, transport, bus = _bus()
    bus.set_torque(True)
    assert arm.torque and transport.torque_log
    bus.write_positions({1: 2600, 2: 5000})                 # 越界的目标被截到 4095
    assert arm.goal[1] == 2600 and arm.goal[2] == 4095
    clock.advance_ns(int(0.1e9))
    assert 2048 < bus.read_states()[0].position < 2600      # 受速度上限约束，不会瞬移
    bus.set_torque(False)
    assert not arm.torque


def test_enabling_torque_does_not_jump_to_a_stale_goal():
    """关扭矩期间人把臂拖走了；模拟舵机保留旧的目标位置（最坏情况），开扭矩后臂必须留在原地。"""
    _, clock, arm, transport, bus = _bus()
    bus.set_torque(True)
    bus.set_torque(False)
    for sid in arm.ids:
        arm.pos[sid] += 900.0                                   # 被人拖远
    stale = dict(arm.goal)
    assert any(abs(arm.pos[s] - stale[s]) > 800 for s in arm.ids)
    before = {s.servo_id: s.position for s in bus.read_states()}
    bus.set_torque(True)
    clock.advance_ns(int(0.3e9))
    after = {s.servo_id: s.position for s in bus.read_states()}
    assert all(abs(after[s] - before[s]) <= 2 for s in before)


def test_torque_is_not_enabled_when_positions_cannot_be_read():
    _, _, _, _, bus = _bus(outage=lambda t: True)
    with pytest.raises(ft.BusError, match="refusing to enable torque"):
        bus.set_torque(True)


@pytest.mark.skipif(importlib.util.find_spec("serial") is not None, reason="pyserial is installed")
def test_real_serial_needs_pyserial_and_says_so():
    with pytest.raises(ft.BusError, match="pyserial"):
        ft.SerialTransport("/dev/null")


# ─── 屏幕毫秒时钟 ─────────────────────────────────────────

@pytest.mark.parametrize("value", [0, 1, 999, 123_456_789, 2**32 - 1, 3_000_000_000])
def test_screen_clock_roundtrip(value):
    assert sc.decode(sc.render(value)) == value


def test_screen_clock_survives_noise_and_blur_but_rejects_garbage():
    rng = np.random.default_rng(0)
    img = sc.render(777_777).astype(np.float64)
    noisy = np.clip(img * 0.7 + 40 + rng.normal(0, 12, img.shape), 0, 255)
    assert sc.decode(noisy) == 777_777
    assert sc.decode(np.full((6, 6 * sc.N_CELLS), 128)) is None            # 糊成一片
    flipped = sc.render(777_777).copy()
    flipped[:, 6 * 10:6 * 11] = 255 - flipped[:, 6 * 10:6 * 11]            # 一格翻转 → 校验不过
    assert sc.decode(flipped) is None


def test_gray_code_adjacent_milliseconds_differ_by_one_cell():
    for v in (999, 1000, 65535):
        a, b = sc.encode_cells(v), sc.encode_cells(v + 1)
        assert sum(x != y for x, y in zip(a[4:36], b[4:36])) == 1


def test_wraparound_difference():
    assert sc.wrapped_diff_ms(5, 2**32 - 3) == 8


# ─── 配置与标定 ───────────────────────────────────────────

def test_calibration_id_is_a_stable_hash_of_the_content():
    from api.collection import arm_format as af
    cfg = default_config()
    cal = cfg.calibration()
    assert af.calibration_id_of(cal) == cal["calibration_id"] and len(cal["calibration_id"]) == 12
    cfg.joints[0].zero_ticks = 2100                                         # 零位改了，编号必须变
    assert cfg.calibration()["calibration_id"] != cal["calibration_id"]
    cfg2 = default_config()
    cfg2.module_id = "OTHER"                                                # 模块编号不参与哈希
    assert cfg2.calibration()["calibration_id"] == cal["calibration_id"]


def test_joint_angle_conversion_and_config_roundtrip():
    from rig.config import RigConfig
    j = default_config().joints[0]
    assert j.to_rad(2048) == 0 and j.to_rad(3072) == pytest.approx(np.pi / 2)
    j.invert = True
    assert j.to_rad(3072) == pytest.approx(-np.pi / 2) and j.from_rad(j.to_rad(2500)) == pytest.approx(2500)
    cfg = default_config()
    assert RigConfig.from_dict(cfg.to_dict()).to_dict() == cfg.to_dict()
    assert cfg.joint_names() == ["s1", "s2", "s3", "s4", "s5", "gripper"]
