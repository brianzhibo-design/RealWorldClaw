"""到货第一天用的软件：扫描、设 ID、读型号、标定、udev 规则。模拟总线，不需要硬件。"""

from __future__ import annotations

import pytest

from rig import calibrate, feetech as ft, sim, udev
from rig.clock import SimClock
from rig.config import default_config, design_config


def _bus(ids):
    arm = sim.SimArm(SimClock(), list(ids))
    return ft.FeetechBus(sim.SimArmTransport(arm), list(ids)), arm


def test_scan_finds_only_present_servos():
    bus, _ = _bus([1, 3, 6])
    assert bus.scan(range(0, 10)) == [1, 3, 6]


def test_set_id_changes_the_only_servo_on_the_bus():
    bus, arm = _bus([1])
    out = ft.set_servo_id(bus, 4)
    assert out == {"old_id": 1, "new_id": 4, "changed": True}
    assert bus.scan(range(0, 10)) == [4]
    assert ft.set_servo_id(bus, 4)["changed"] is False


def test_set_id_refuses_when_more_than_one_servo_is_on_the_bus():
    bus, _ = _bus([1, 2])
    with pytest.raises(ft.BusError, match="只接一只"):
        ft.set_servo_id(bus, 5)
    assert bus.scan(range(0, 10)) == [1, 2]  # 什么都没改


def test_set_id_refuses_an_empty_bus_and_bad_ids():
    bus, _ = _bus([])
    with pytest.raises(ft.BusError):
        ft.set_servo_id(bus, 2)
    bus, _ = _bus([1])
    for bad in (0, 254):
        with pytest.raises(ft.BusError, match="1–253"):
            ft.set_servo_id(bus, bad)


def test_read_model_reports_number_and_name():
    bus, arm = _bus([1, 2])
    arm.models[2] = 4321
    assert ft.read_model(bus, 1) == {"servo_id": 1, "model_number": 777, "model": "STS3215"}
    assert ft.read_model(bus, 2)["model"] == "unknown"


def test_register_read_write_roundtrip_on_sim():
    bus, _ = _bus([1])
    assert bus.read_register(1, ft.ADDR_MODEL_NUMBER, 2) == ft.to_u16_bytes(777)


def test_calibration_captures_zero_range_and_direction(tmp_path):
    cfg = default_config()
    clock = SimClock()
    arm = sim.SimArm(clock, [j.servo_id for j in cfg.joints], start_ticks=[2100, 1900, 2048, 2000, 2200, 2048])
    bus = ft.open_bus(cfg, sim.SimArmTransport(arm))
    zero = calibrate.capture_zero(bus, cfg)
    assert zero["s1"] == 2100 and zero["s2"] == 1900
    swing = {"n": 0}

    def tick(_):  # 模拟人手把每个关节掰过去再掰回来
        swing["n"] += 1
        for sid in arm.ids:
            arm.pos[sid] = zero_of[sid] + (600 if swing["n"] % 2 else -600)

    zero_of = {j.servo_id: zero[j.name] for j in cfg.joints}
    ranges = calibrate.sweep_range(bus, cfg, clock, duration_s=0.2, step_s=0.02, on_tick=tick)
    assert ranges["s1"] == (1500, 2700)
    assert calibrate.detect_direction(2000, 2300) is False and calibrate.detect_direction(2000, 1700) is True
    assert calibrate.detect_direction(2000, 2010) is None
    cal = calibrate.build_calibration(cfg, zero, ranges, invert={"s2": True, "s3": None}, operator="t")
    by = {j["name"]: j for j in cal["joints"]}
    assert by["s2"]["invert"] is True and by["s1"]["invert"] is False
    assert any("s3" in w and "方向" in w for w in cal["warnings"])
    path = tmp_path / "cal.json"
    calibrate.save_calibration(cal, path)
    new = calibrate.apply_calibration(cfg, calibrate.load_calibration(path))
    assert new.joints[0].zero_ticks == 2100 and new.joints[1].invert is True
    assert new.config_status == "calibrated_limits_not_hardware_checked"
    assert cfg.joints[0].zero_ticks != 2100 or cfg.config_status != new.config_status  # 原配置没被改


def test_calibration_warns_when_the_hand_range_is_far_short_of_the_design_limit():
    cfg = design_config()
    zero = {j.name: 2048 for j in cfg.joints}
    ranges = {j.name: (2000, 2100) for j in cfg.joints}  # 只掰了 17°
    cal = calibrate.build_calibration(cfg, zero, ranges)
    assert any("80%" in w for w in cal["warnings"])


def test_calibration_file_schema_is_checked(tmp_path):
    (tmp_path / "x.json").write_text('{"schema": "other"}')
    with pytest.raises(ValueError):
        calibrate.load_calibration(tmp_path / "x.json")


def test_udev_rules_use_the_configured_names_and_refuse_unfilled_values():
    cfg = design_config()
    with pytest.raises(ValueError, match="没填"):
        udev.render_rules(cfg, arm_vid_pid=("<VID>", "<PID>"), camera_ports={})
    text = udev.render_rules(cfg, arm_vid_pid=("1a86", "55d3"), camera_ports={"wrist": "1-1.2", "overview": "1-1.3"})
    assert 'SYMLINK+="rwc_arm"' in text and 'SYMLINK+="rwc_cam_wrist"' in text and 'SYMLINK+="rwc_cam_scene"' in text
    assert 'KERNELS=="1-1.2"' in text
    draft = udev.render_rules(cfg, arm_vid_pid=("<VID>", "<PID>"), camera_ports={}, allow_placeholders=True)
    assert "<VID>" in draft


def test_cli_scan_set_id_and_read_model(monkeypatch, capsys):
    from cli import rig_cli

    arm = sim.SimArm(SimClock(), [1])
    monkeypatch.setattr(rig_cli, "_TRANSPORT_FOR_TESTS", sim.SimArmTransport(arm))
    assert rig_cli.main(["scan", "--last", "8"]) == 0 and '"found": [1]' in capsys.readouterr().out
    assert rig_cli.main(["set-id", "3"]) == 0
    capsys.readouterr()
    assert rig_cli.main(["scan", "--last", "8"]) == 0 and '"found": [3]' in capsys.readouterr().out
    assert rig_cli.main(["read-model", "3"]) == 0 and "STS3215" in capsys.readouterr().out


def test_cli_apply_calibration_and_udev(tmp_path, capsys):
    from cli import rig_cli

    cfg = design_config()
    rig_cli.save_config(cfg, tmp_path / "c.json")
    cal = calibrate.build_calibration(cfg, {j.name: 2000 for j in cfg.joints}, {})
    calibrate.save_calibration(cal, tmp_path / "cal.json")
    assert (
        rig_cli.main(
            [
                "apply-calibration",
                "--config",
                str(tmp_path / "c.json"),
                "--calibration",
                str(tmp_path / "cal.json"),
                "--out",
                str(tmp_path / "o.json"),
            ]
        )
        == 0
    )
    assert rig_cli.load_config(tmp_path / "o.json").joints[0].zero_ticks == 2000
    assert rig_cli.main(["udev-rules", "--draft"]) == 0 and "SYMLINK" in capsys.readouterr().out
    with pytest.raises(ValueError):
        rig_cli.main(["udev-rules"])
