"""台架命令行。

    python -m cli.rig_cli sim-session --out /tmp/rig-demo            # 没有硬件：整条流程用模拟臂跑一遍
    python -m cli.rig_cli qc <采集包目录>                              # 对一条臂采集包跑质检
    python -m cli.rig_cli export <目录> [<目录> ...] --out <数据集目录>  # 导出 LeRobot v3
    python -m cli.rig_cli write-config cfg.json                        # 写一份占位配置，改成实物的舵机 ID 等
    python -m cli.rig_cli record --config cfg.json --out DIR --task "擦桌子"   # 真机（未实测，需要 pyserial 与 opencv）
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from api.collection import arm_format as af
from api.collection.arm_qc import ArmQCContext, run_arm_qc
from api.collection.export_lerobot_arm import export_lerobot_arm
from rig.agent import ConsoleSpeaker, Director, ScriptedModel, TaskSpec
from rig.config import design_config, load_config, save_config
from rig.session import AttemptPlan, BenchSession, SimOperator, build_sim_rig

SIM_TASKS = {
    "wipe": TaskSpec("wipe-demo", "wipe", "把桌面上的污渍擦干净", duration_s=(4.0, 60.0)),
    "pick_place": TaskSpec("pickplace-demo", "pick_place", "把方块从左边抓起来放进盒子", duration_s=(4.0, 60.0)),
}


def _sim_session(args) -> int:
    out = Path(args.out)
    rig = build_sim_rig(with_force=args.with_force)
    director = Director(ScriptedModel(), ConsoleSpeaker(), max_attempts=3)
    plans = ([AttemptPlan(bus_outage_s=(3.0, 3.4)), AttemptPlan(static=True), AttemptPlan()]
             if args.defective_first else [AttemptPlan()])
    session = BenchSession(rig=rig, director=director, operator=SimOperator(rig, plans), store_dir=out / "episodes",
                           operator_id="op_sim")
    sync = session.measure_sync()
    print(f"实测同步：{json.dumps({k: v['offset_ms'] for k, v in sync['cameras'].items()})} ms（模拟）")
    accepted = []
    for name in args.tasks.split(","):
        task = SIM_TASKS[name]
        plans_for_task = [AttemptPlan(kind=task.kind, bus_outage_s=p.bus_outage_s, static=p.static,
                                      duration_s=p.duration_s) for p in plans]
        session.operator = SimOperator(rig, plans_for_task, seed=hash(name) & 0xFF)
        outcome = session.run_task(task)
        print(f"任务 {name}: {'合格' if outcome.accepted else '未通过'}，共 {len(outcome.attempts)} 次")
        if outcome.accepted_path:
            accepted.append({"storage_dir": outcome.accepted_path})
    if accepted:
        summary = export_lerobot_arm(out_dir=out / "lerobot_v3", episodes=accepted, raw_dir=out / "raw")
        print(f"已导出 {summary['total_episodes']} 条、{summary['total_frames']} 帧到 {out / 'lerobot_v3'}")
    return 0


def _qc(args) -> int:
    ep = af.load_arm_episode(args.path, verify_checksums=True)
    report = run_arm_qc(ep, context=ArmQCContext())
    print(json.dumps(report, ensure_ascii=False, indent=2) if args.json else
          f"{report['verdict']}  失败 {report['failed_checks']}  存疑 {report['warned_checks']}")
    return 0 if report["verdict"] == "passed" else 1


def _export(args) -> int:
    summary = export_lerobot_arm(out_dir=Path(args.out), episodes=[{"storage_dir": p} for p in args.paths],
                                 raw_dir=Path(args.raw) if args.raw else None, include_replays=args.include_replays)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


def _write_config(args) -> int:
    if args.so101:
        from rig.config import so101_config
        save_config(so101_config(), args.path)
        print(f"已写入 {args.path}（SO-101 主从臂，资料值与占位，未实测；到货逐项核对后再改）")
        return 0
    save_config(design_config(), args.path)
    print(f"已写入 {args.path}（RWC-B1 第一台的设计值，未实测；到货逐项核对后再改）")
    return 0


def _measure_sync(args) -> int:                    # pragma: no cover - 需要真实设备
    from rig.screen_display import ScreenClockServer
    from rig.session import Rig
    rig = Rig(load_config(args.config))
    server = ScreenClockServer(rig.clock)
    server.start()
    print(f"在接相机对着的那块屏幕上，用浏览器全屏打开：{server.url}")
    print("两路相机都要拍到整个黑框靶标（每格至少约 8 个像素）。页面连上后自动开始。")
    if not server.wait_for_page(120):
        print("等了 120 秒页面没有连上，放弃。")
        return 1
    result = rig.measure_sync(server, duration_s=args.duration, display_latency_bound_ms=args.display_latency_bound_ms)
    Path(args.out).write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"usable": result["usable"], "offsets_ms": {k: v["offset_ms"] for k, v in
                                                                 result["cameras"].items()},
                      "inter_camera_ms": result["inter_camera_ms"], "uncertainty_ms": result["uncertainty_ms"]},
                     ensure_ascii=False, indent=2))
    server.stop()
    return 0 if result["usable"] else 1


def _measure_sync_led(args) -> int:                # pragma: no cover - 需要真实设备
    from rig.led_reference import GpioLedBoard, measure_sync_led, merge_sync
    from rig.recorder import utc_now_iso
    from rig.session import Rig
    config = load_config(args.config)
    for c in config.cameras:
        c.exposure = args.exposure if args.exposure is not None else c.exposure
    rig = Rig(config)
    board = GpioLedBoard.from_pin_file(args.led_pins)
    setup = {c.name: {"width": c.width, "height": c.height, "fps": c.fps, "exposure": c.exposure,
                      "fourcc": c.fourcc} for c in config.cameras}
    result = measure_sync_led(rig.cameras, rig.clock, board, duration_s=args.duration, hold_ms=args.hold_ms,
                              wall_time=utc_now_iso, locate=True, setup=setup)
    if args.screen_json:
        result = merge_sync(result, json.loads(Path(args.screen_json).read_text(encoding="utf-8")))
    Path(args.out).write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"usable": result["usable"], "offsets_ms": {k: v["offset_ms"] for k, v in
                                                                 result["cameras"].items()},
                      "uncertainty_ms": result["uncertainty_ms"]}, ensure_ascii=False, indent=2))
    return 0 if result["usable"] else 1


def _record(args) -> int:                          # pragma: no cover - 需要真实设备
    from rig.session import Rig
    config = load_config(args.config)
    rig = Rig(config)
    model = ScriptedModel()
    if args.model:
        from rig.llm import build_model
        model = build_model(args.model)
        print(f"将调用外部模型 {model!r}：指令文字和质检结论会发到该服务。")
    director = Director(model, ConsoleSpeaker())
    sync = json.loads(Path(args.sync).read_text(encoding="utf-8")) if args.sync else {}
    from rig.console import StdinCommands
    console = StdinCommands()
    console.start()
    session = BenchSession(rig=rig, director=director, operator=_KeyboardOperator(console), store_dir=Path(args.out),
                           operator_id=args.operator_id, sync_measured=sync, soft_stop=console.soft_stop)
    if not sync:
        print("没有同步实测值（先跑 measure-sync 并用 --sync 传入），这次每一条都会被标为待复核。")
    print("终端按键：回车 = 示教键（开始/结束）；g 回车 = 夹爪开合；s 回车 = 软件停止（重放时）。")
    print("软件停止不能代替旁边站人、手按急停。")
    outcome = session.run_task(TaskSpec("task-" + args.out.strip("/").split("/")[-1], "custom", args.task),
                               replay=not args.no_replay)
    return 0 if outcome.accepted else 1


class _KeyboardOperator:                           # pragma: no cover
    """真人操作：示教键、夹爪键都来自终端输入。"""

    def __init__(self, console) -> None:
        self.console = console
        self.gripper = console
        self.keyboard_gripper = False      # 主从遥操作时夹爪跟主臂；要用键盘开合夹爪就改成 True

    def prepare(self, instruction, attempt):
        return self.console


def _bus_from(args):
    from rig import feetech as ft
    cfg = load_config(args.config) if getattr(args, "config", None) else design_config()
    if getattr(args, "port", None):
        cfg.bus.port = args.port
    return cfg, ft.open_bus(cfg, _TRANSPORT_FOR_TESTS)


_TRANSPORT_FOR_TESTS = None          # 测试里换成模拟传输；真机为 None（打开串口）


def _scan(args) -> int:
    cfg, bus = _bus_from(args)
    found = bus.scan(range(args.first, args.last + 1))
    print(json.dumps({"found": found}))
    return 0 if found else 1


def _set_id(args) -> int:
    from rig import feetech as ft
    cfg, bus = _bus_from(args)
    print("总线上必须只接这一只舵机。")
    try:
        print(json.dumps(ft.set_servo_id(bus, args.new_id)))
    except ft.BusError as exc:
        print(f"没改：{exc}")
        return 2
    return 0


def _read_model(args) -> int:
    from rig import feetech as ft
    cfg, bus = _bus_from(args)
    for sid in args.ids or [j.servo_id for j in cfg.joints]:
        try:
            print(json.dumps(ft.read_model(bus, sid)))
        except ft.BusError as exc:
            print(json.dumps({"servo_id": sid, "error": str(exc)}))
    return 0


def _calibrate(args) -> int:                                   # pragma: no cover - 需要真机和人手
    from rig import calibrate
    from rig.clock import RealClock
    cfg, bus = _bus_from(args)
    input("把臂摆到零位姿态，回车读零位……")
    zero = calibrate.capture_zero(bus, cfg)
    input(f"回车开始记行程，之后 {args.sweep_s:.0f} 秒内把每个关节慢慢掰到两端……")
    ranges = calibrate.sweep_range(bus, cfg, RealClock(), duration_s=args.sweep_s)
    cal = calibrate.build_calibration(cfg, zero, ranges, operator=args.operator, note=args.note)
    calibrate.save_calibration(cal, args.out)
    for w in cal["warnings"]:
        print("注意：" + w)
    print(f"已写 {args.out}；用 apply-calibration 写回配置。")
    return 0


def _calibrate_so101(args) -> int:                  # pragma: no cover - 需要真机和人手
    from rig import calibrate, feetech as ft
    from rig.clock import RealClock
    cfg = load_config(args.config)
    fbus, lbus = ft.open_bus(cfg), ft.open_leader_bus(cfg)
    clock = RealClock()
    fj, lj = cfg, calibrate._Joints(cfg.leader.joints)
    input("两条臂都断扭矩。把两条臂摆到同一个零位姿态（按设计图），回车读零位……")
    zero_f, zero_l = calibrate.capture_zero(fbus, fj), calibrate.capture_zero(lbus, lj)
    input(f"回车开始记行程：先动从臂，{args.sweep_s:.0f} 秒内把每个关节慢慢掰到两端……")
    range_f = calibrate.sweep_range(fbus, fj, clock, duration_s=args.sweep_s)
    input(f"再动主臂，回车开始，{args.sweep_s:.0f} 秒……")
    range_l = calibrate.sweep_range(lbus, lj, clock, duration_s=args.sweep_s)
    input("把两条臂都摆到同一个姿态 B（每个关节离开零位约 30°，按设计图的正方向），回车读姿态 B……")
    pose_f, pose_l = calibrate.capture_zero(fbus, fj), calibrate.capture_zero(lbus, lj)
    cal = calibrate.build_pair_calibration(cfg, zero_f, zero_l, range_f, range_l, pose_f, pose_l,
                                           operator=args.operator, note=args.note)
    calibrate.save_calibration(cal, args.out)
    for w in cal["warnings"]:
        print("注意：" + w)
    print(f"已写 {args.out}；用 apply-calibration 写回配置，再用 teleop-dryrun 看映射。")
    return 0


def _teleop_dryrun(args) -> int:                    # pragma: no cover - 需要真机
    from rig import feetech as ft
    from rig.clock import RealClock
    from rig.teleop import TeleopController, dry_run_table
    cfg = load_config(args.config)
    ctl = TeleopController(None, ft.open_bus(cfg), ft.open_leader_bus(cfg), cfg, RealClock())
    for row in dry_run_table(ctl, RealClock(), duration_s=args.duration):
        print(json.dumps(row, ensure_ascii=False))
    return 0


def _apply_calibration(args) -> int:
    from rig import calibrate
    cfg = calibrate.apply_any(load_config(args.config), calibrate.load_calibration(args.calibration))
    save_config(cfg, args.out)
    print(f"已写 {args.out}（config_status = {cfg.config_status}）")
    return 0


def _udev_rules(args) -> int:
    from rig import udev
    cfg = load_config(args.config) if args.config else design_config()
    ports = dict(p.split("=", 1) for p in args.camera_port or [])
    text = udev.render_rules(cfg, arm_vid_pid=(args.arm_vid, args.arm_pid), camera_ports=ports,
                             allow_placeholders=args.draft, arm_port=args.arm_port, leader_port=args.leader_port)
    print(text, end="")
    return 0


def _compare_sim(args) -> int:
    from rig import compare
    line = compare.JudgingLine(n_tasks=args.n_tasks)
    result = compare.run_comparison(Path(args.out), line)
    print((Path(args.out) / "compare_table.md").read_text(encoding="utf-8"))
    return 0 if result else 1


def _led_selfcheck(args) -> int:                    # pragma: no cover - 需要真实设备
    import time as _t
    from rig.led_reference import GpioLedBoard, measure_sync_led
    from rig.recorder import utc_now_iso
    from rig.session import Rig
    config = load_config(args.config)
    board = GpioLedBoard.from_pin_file(args.led_pins)
    print("LED 板自检：依次显示序号 0..15，每个 0.4 秒，请肉眼看图案在变。")
    for v in range(16):
        board.set_value(v)
        _t.sleep(0.4)
    board.off()
    rig = Rig(config)
    result = measure_sync_led(rig.cameras, rig.clock, board, duration_s=3.0, hold_ms=30.0, wall_time=utc_now_iso,
                              locate=True, setup={})
    print(json.dumps({"usable": result["usable"], "decoded": {k: v.get("decoded_ratio") for k, v in
                                                              result["cameras"].items()}}, ensure_ascii=False))
    return 0 if result["usable"] else 1


def _calibrate_force(args) -> int:                  # pragma: no cover - 需要真实设备
    from rig import force
    from rig.clock import RealClock
    config = load_config(args.config)
    f = config.force
    sensor = force.Nau7802Sensor(force.LinuxI2C(f.i2c_bus, f.i2c_address), RealClock(), rate_sps=f.adc_rate_sps,
                                 pga_gain=f.pga_gain)
    sensor.start()
    input("空载（夹爪里什么都没有），回车取零点……")
    zero = sensor.tare()
    points = []
    while True:
        txt = input("放上砝码，输入质量（克）回车；直接回车结束：").strip()
        if not txt:
            break
        vals = [sensor.read_once() for _ in range(40)]
        raws = [v.raw for v in vals if v is not None]
        if len(raws) < 20:
            print("读数不够，重来")
            continue
        points.append((float(txt), sum(raws) / len(raws)))
        print(f"  {txt} g → 读数均值 {points[-1][1]:.1f}")
    scale = force.fit_scale(points, zero)
    force.save_calibration(args.out, args.gripper_id, zero, scale, points)
    print(f"零点 {zero:.1f}，系数 {scale:.6g} N/计数，已写入 {args.out}（砝码点数 {len(points)}）")
    sensor.stop()
    return 0


def _ina226_read(args, sensor=None, sleep=None) -> int:
    """单独读 INA226：连读几次，打印总电流和总线电压（到货第一天核对接线、量空载/保持电流用）。未实测。"""
    import time
    config = load_config(args.config) if args.config else None
    pc = config.protection if config else None
    bus = args.i2c_bus or (pc.ina226_i2c_bus if pc else "")
    addr = args.address if args.address is not None else (pc.ina226_address if pc else 0x40)
    shunt = args.shunt_ohm if args.shunt_ohm is not None else (pc.shunt_ohm if pc else 0.01)
    if sensor is None:
        if not bus:
            print("没有 I²C 设备：用 --i2c-bus /dev/i2c-N，或在配置 protection.ina226_i2c_bus 里填")
            return 2
        from rig.protection import Ina226Sensor
        sensor = Ina226Sensor.from_i2c(bus, addr, shunt)
    sleep = sleep or time.sleep
    vals, volts = [], []
    for _ in range(args.samples):
        ma, v = sensor.poll_ma(), sensor.bus_voltage_v()
        if ma is not None:
            vals.append(ma)
            volts.append(v)
            print(f"电流 {ma:8.1f} mA   总线电压 {v if v is not None else float('nan'):6.2f} V")
        else:
            print("读不到（检查接线、总线号、地址）")
        sleep(args.interval)
    if not vals:
        return 1
    print(f"共 {len(vals)}/{args.samples} 次读到：最小 {min(vals):.1f}，最大 {max(vals):.1f}，"
          f"平均 {sum(vals) / len(vals):.1f} mA（分流电阻按 {shunt} Ω 换算）")
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="rig_cli")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("sim-session")
    s.add_argument("--out", required=True)
    s.add_argument("--tasks", default="wipe,pick_place")
    s.add_argument("--defective-first", action="store_true", help="操作者前两次做得不合格，演示请对方重来")
    s.add_argument("--with-force", action="store_true")
    s.set_defaults(fn=_sim_session)
    q = sub.add_parser("qc")
    q.add_argument("path")
    q.add_argument("--json", action="store_true")
    q.set_defaults(fn=_qc)
    e = sub.add_parser("export")
    e.add_argument("paths", nargs="+")
    e.add_argument("--out", required=True)
    e.add_argument("--raw")
    e.add_argument("--include-replays", action="store_true")
    e.set_defaults(fn=_export)
    w = sub.add_parser("write-config")
    w.add_argument("path")
    w.add_argument("--so101", action="store_true", help="写 SO-101 主从臂配置（默认是自造臂的设计配置）")
    w.set_defaults(fn=_write_config)
    ml = sub.add_parser("measure-sync-led", help="真机：相机拍 LED 板，测相机时间戳的绝对偏差（未实测）")
    ml.add_argument("--config", required=True)
    ml.add_argument("--out", required=True)
    ml.add_argument("--led-pins", required=True, help="仓库外的 json 文件，{\"pins\": [...]} 与格子顺序对应")
    ml.add_argument("--duration", type=float, default=8.0)
    ml.add_argument("--hold-ms", type=float, default=5.0)
    ml.add_argument("--exposure", type=float, default=None, help="固定的短曝光（设备单位）")
    ml.add_argument("--screen-json", help="屏幕法的结果 json，作为交叉核对并入")
    ml.set_defaults(fn=_measure_sync_led)
    m = sub.add_parser("measure-sync", help="真机：开屏幕时钟页面，相机拍屏幕，把实测同步写成 json（未实测）")
    m.add_argument("--config", required=True)
    m.add_argument("--out", required=True)
    m.add_argument("--duration", type=float, default=6.0)
    m.add_argument("--display-latency-bound-ms", type=float, default=35.0, help="屏幕延迟上界（假设值）")
    m.set_defaults(fn=_measure_sync)
    for name, fn, hlp in (
        ("scan", _scan, "扫描总线上应答的舵机 ID"),
        ("set-id", _set_id, "给总线上唯一的一只舵机改 ID"),
        ("read-model", _read_model, "读舵机型号号码"),
    ):
        sp = sub.add_parser(name, help=hlp + "（未实测）")
        sp.add_argument("--config")
        sp.add_argument("--port")
        if name == "scan":
            sp.add_argument("--first", type=int, default=0)
            sp.add_argument("--last", type=int, default=20)
        if name == "set-id":
            sp.add_argument("new_id", type=int)
        if name == "read-model":
            sp.add_argument("ids", nargs="*", type=int)
        sp.set_defaults(fn=fn)
    c = sub.add_parser("calibrate", help="真机：标零位和行程（未实测）")
    c.add_argument("--config")
    c.add_argument("--port")
    c.add_argument("--out", default="rig_calibration.json")
    c.add_argument("--sweep-s", type=float, default=30.0)
    c.add_argument("--operator", default="")
    c.add_argument("--note", default="")
    c.set_defaults(fn=_calibrate)
    c1 = sub.add_parser("calibrate-so101", help="真机：SO-101 主从臂成对标定（未实测）")
    c1.add_argument("--config", required=True)
    c1.add_argument("--out", default="so101_calibration.json")
    c1.add_argument("--sweep-s", type=float, default=30.0)
    c1.add_argument("--operator", default="")
    c1.add_argument("--note", default="")
    c1.set_defaults(fn=_calibrate_so101)
    td = sub.add_parser("teleop-dryrun", help="真机：只读主从臂，打印映射后的目标位置，不写从臂（未实测）")
    td.add_argument("--config", required=True)
    td.add_argument("--duration", type=float, default=10.0)
    td.set_defaults(fn=_teleop_dryrun)
    ac = sub.add_parser("apply-calibration", help="把标定文件写回配置")
    ac.add_argument("--config", required=True)
    ac.add_argument("--calibration", required=True)
    ac.add_argument("--out", required=True)
    ac.set_defaults(fn=_apply_calibration)
    u = sub.add_parser("udev-rules", help="生成 udev 规则文本（未实测）")
    u.add_argument("--config")
    u.add_argument("--arm-vid", default="<VID>")
    u.add_argument("--arm-pid", default="<PID>")
    u.add_argument("--arm-port", default="", help="从臂转接板的 USB 口路径（有主臂时必填）")
    u.add_argument("--leader-port", default="", help="主臂转接板的 USB 口路径（有主臂时必填）")
    u.add_argument("--camera-port", action="append", help="相机名=USB 口路径，可重复")
    u.add_argument("--draft", action="store_true", help="允许留着没填的占位")
    u.set_defaults(fn=_udev_rules)
    ls = sub.add_parser("led-selfcheck", help="真机：LED 板自检（未实测）")
    ls.add_argument("--config", required=True)
    ls.add_argument("--led-pins", required=True, help="仓库外的 JSON 文件")
    ls.set_defaults(fn=_led_selfcheck)
    ir = sub.add_parser("ina226-read", help="真机：单独读 INA226 总电流和总线电压（未实测）")
    ir.add_argument("--config", help="配置文件；不给就必须给 --i2c-bus")
    ir.add_argument("--i2c-bus", help="如 /dev/i2c-N；不给用配置里的 protection.ina226_i2c_bus")
    ir.add_argument("--address", type=lambda x: int(x, 0), help="默认用配置里的地址（0x40）")
    ir.add_argument("--shunt-ohm", type=float, help="默认用配置里的分流电阻（0.01）")
    ir.add_argument("--samples", type=int, default=20)
    ir.add_argument("--interval", type=float, default=0.1)
    ir.set_defaults(fn=_ina226_read)
    cf = sub.add_parser("calibrate-force", help="真机：NAU7802 砝码标定（未实测）")
    cf.add_argument("--config", required=True)
    cf.add_argument("--gripper-id", required=True)
    cf.add_argument("--out", default="force_calibration.json")
    cf.set_defaults(fn=_calibrate_force)
    cs = sub.add_parser("compare-sim", help="对比录制（模拟）：同任务录普通/我们两批，同一判定线打分")
    cs.add_argument("--out", required=True)
    cs.add_argument("--n-tasks", type=int, default=20)
    cs.set_defaults(fn=_compare_sim)
    r = sub.add_parser("record")
    r.add_argument("--config", required=True)
    r.add_argument("--out", required=True)
    r.add_argument("--task", required=True)
    r.add_argument("--operator-id", default="op_unset")
    r.add_argument("--no-replay", action="store_true")
    r.add_argument("--sync", help="measure-sync 写出的 json；不给就不带同步实测值")
    r.add_argument("--model", help="anthropic:<model_id> 或 openai:<model_id>@<base_url>；不给就用离线占位。"
                                   "密钥从环境变量 RWC_LLM_API_KEY 取；给了才会联网")
    r.set_defaults(fn=_record)
    args = p.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
