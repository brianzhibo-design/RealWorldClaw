"""采集会话：agent 下指令 → 操作者示教并录制 → 立刻质检 → 不合格就请重来 → 合格后重放一遍。

`build_sim_rig` 用模拟臂、模拟相机拼出一整套台架，没有硬件时用它跑通整条流程。
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

from api.collection import arm_format as af
from api.collection.arm_qc import ArmQCConfig, ArmQCContext, run_arm_qc

from . import feetech as ft
from . import sim
from .agent import Director, Instruction, Review, TaskSpec
from .clock import SimClock
from .config import RigConfig, default_config
from .devices import StubMp4Sink
from .recorder import EpisodeMeta, EpisodeRecorder, utc_now_iso
from .sync_probe import measure_sync
from .gripper import ScriptedGripperToggle
from .teleop import TeleopController
from .teach import ButtonSource, ReplayResult, ScriptedButton, TeachController


@dataclass
class SimRig:
    config: RigConfig
    clock: SimClock
    arm: sim.SimArm
    transport: sim.SimArmTransport
    bus: ft.FeetechBus
    cameras: dict
    force: Optional[sim.SimForceSensor]
    recorder: EpisodeRecorder
    teach: TeachController
    current: Optional[object] = None             # 模拟电流传感器（有就用于保护）
    leader_arm: Optional[sim.SimArm] = None      # 主从遥操作：模拟的主臂（人手拖它）
    leader_bus: Optional[ft.FeetechBus] = None
    teleop: Optional[object] = None
    gripper_limits: Optional[dict] = None        # 夹爪限力写入后读回的结果

    def fresh_cameras(self) -> dict:
        return {name: _clone_camera(cam) for name, cam in self.cameras.items()}


def _clone_camera(cam: sim.SimCamera) -> sim.SimCamera:
    return sim.SimCamera(cam.name, cam.clock, fps=cam.fps, width=cam.width, height=cam.height, defects=cam.defects,
                         seed=hash(cam.name) & 0xFFFF)


def module_has_force(config: RigConfig) -> bool:
    """这个配置要不要建力传感器（NAU7802）：配置里开了、填了 I²C 设备，且模块带夹爪（自造夹爪或 SO-101）。"""
    return bool(config.force.enabled and config.force.i2c_bus and config.module_kind in ("gripper", "so101"))


def configure_gripper_limits(bus, config: RigConfig) -> Optional[dict]:
    """从臂连上后给夹爪写限力并读回核对（扭矩此时是关的）。没有夹爪（擦拭模块）或配置关掉就不做。
    读回不一致会抛 BusError，不要带着没限力的夹爪往下走。"""
    grip = next((j for j in config.joints if j.kind == "gripper"), None)
    if grip is None or not config.gripper_limits.enabled:
        return None
    return ft.apply_gripper_limits(bus, grip.servo_id, config.gripper_limits)


def build_sim_rig(config: Optional[RigConfig] = None, *, camera_defects: Optional[dict] = None,
                  with_force: bool = False, with_current: bool = False, seed: int = 0) -> SimRig:
    cfg = config or default_config()
    if cfg.module_id == "UNSET":
        cfg.module_id = "SIM-0001"            # 模拟模块编号；真机以后从接口上的 ID 芯片读
    clock = SimClock()
    arm = sim.SimArm(clock, [j.servo_id for j in cfg.joints], seed=seed)
    transport = sim.SimArmTransport(arm)
    bus = ft.open_bus(cfg, transport)
    defects = camera_defects or {"wrist": sim.SimCameraDefects(bias_ms=3.4, jitter_ms=0.4),
                                 "overview": sim.SimCameraDefects(bias_ms=4.2, jitter_ms=0.4)}
    cameras = {c.name: sim.SimCamera(c.name, clock, fps=c.fps, width=c.width, height=c.height,
                                     defects=defects.get(c.name), seed=seed + i) for i, c in enumerate(cfg.cameras)}
    force = sim.SimForceSensor(clock, rate_hz=cfg.force.rate_hz, seed=seed) if with_force else None
    recorder = EpisodeRecorder(cfg, bus, cameras, force, clock,
                               sink_factory=lambda c, p: StubMp4Sink(p, c.width, c.height, c.fps))
    teach = TeachController(recorder, bus, cfg, clock)
    gripper_limits = configure_gripper_limits(bus, cfg)
    transport.torque_log.clear()                    # 连上后的限力写入不算一次示教的扭矩记录
    current = sim.SimCurrentSensor(arm) if with_current else None
    rig = SimRig(cfg, clock, arm, transport, bus, cameras, force, recorder, teach, current)
    rig.gripper_limits = gripper_limits
    if cfg.leader is not None:
        rig.leader_arm = sim.SimArm(clock, [j.servo_id for j in cfg.leader.joints], seed=seed + 100)
        rig.leader_bus = ft.open_leader_bus(cfg, sim.SimArmTransport(rig.leader_arm))
        rig.teleop = TeleopController(recorder, bus, rig.leader_bus, cfg, clock)
    return rig


class Rig:
    """真实台架：真串口总线 + 真相机。**依赖 pyserial 与 opencv，没有在实物上跑过。**"""

    def __init__(self, config: RigConfig, out_video_sink=None) -> None:     # pragma: no cover - 需要真实设备
        from .clock import RealClock
        from .devices import OpenCVCamera, OpenCVVideoSink
        self.clock = RealClock()
        bus = ft.open_bus(config)
        present = {j.servo_id for j in config.joints if bus.ping(j.servo_id)}
        config = config.without_optional(present)       # 擦拭模块没有夹爪舵机：按 ID 1–5 工作
        bus.servo_ids = [j.servo_id for j in config.joints]
        self.config, self.bus = config, bus
        self.gripper_limits = configure_gripper_limits(bus, config)
        self.current = None
        if config.protection.ina226_i2c_bus:
            from .protection import Ina226Sensor
            self.current = Ina226Sensor.from_i2c(config.protection.ina226_i2c_bus, config.protection.ina226_address,
                                                 config.protection.shunt_ohm)
        self.cameras = {c.name: OpenCVCamera(c, self.clock) for c in config.cameras}
        self.force = None
        if module_has_force(config):
            from .force import LinuxI2C, Nau7802Sensor
            self.force = Nau7802Sensor(LinuxI2C(config.force.i2c_bus, config.force.i2c_address), self.clock,
                                       rate_sps=config.force.adc_rate_sps, pga_gain=config.force.pga_gain,
                                       zero_raw=config.force.offset, scale_n_per_count=config.force.gain)
        sink = out_video_sink or (lambda c, p: OpenCVVideoSink(p, c.width, c.height, c.fps))
        self.recorder = EpisodeRecorder(config, self.bus, self.cameras, self.force, self.clock, sink_factory=sink)
        self.teach = TeachController(self.recorder, self.bus, config, self.clock)
        self.leader_bus = self.teleop = None
        if config.leader is not None:
            self.leader_bus = ft.open_leader_bus(config)
            self.teleop = TeleopController(self.recorder, self.bus, self.leader_bus, config, self.clock)

    def fresh_cameras(self) -> dict:                                        # pragma: no cover
        return self.cameras

    def measure_sync(self, display_server, *, duration_s: float = 4.0,
                     display_latency_bound_ms: float = 35.0) -> dict:      # pragma: no cover - 需要真相机与屏幕
        """display_server 是已启动、页面已打开的 `ScreenClockServer`。真相机画面是整张图，所以先找靶标再读。"""
        return measure_sync(self.cameras, self.clock, duration_s=duration_s, wall_time=utc_now_iso, locate=True,
                            display=display_server.display_stats(),
                            display_latency_bound_ms=display_latency_bound_ms)


@dataclass
class AttemptPlan:
    """模拟操作者这一次怎么做：多长、什么动作、有没有故障。"""

    kind: str = "wipe"
    duration_s: float = 9.0
    static: bool = False                    # 按了键但几乎没动
    bus_outage_s: Optional[tuple] = None    # (起, 止)：相对示教开始的秒，这段时间总线没有应答
    grip_toggles_s: Optional[tuple] = None  # 相对示教开始的秒：每个时刻按一次夹爪键；None = 抓放默认三次，擦拭没有


class SimOperator:
    """代替真人：按计划动一动臂、按两下示教键。真机上这一层是人加实体按键。"""

    def __init__(self, rig: SimRig, plans: Optional[list[AttemptPlan]] = None, seed: int = 0) -> None:
        self.rig = rig
        self.plans = plans or [AttemptPlan()]
        self.seed = seed

    def prepare(self, instruction: Instruction, attempt: int) -> ButtonSource:
        plan = self.plans[min(attempt - 1, len(self.plans) - 1)]
        rig, clock = self.rig, self.rig.clock
        n = len(rig.config.joints)
        motion = (sim.pick_place_motion if plan.kind == "pick_place" else sim.wipe_motion)(n, seed=self.seed + attempt)
        if plan.static:
            motion = lambda t, base=[2048.0] * n: list(base)           # noqa: E731
        if getattr(rig, "leader_arm", None) is not None:
            # 人先把主臂摆到从臂旁边，按下示教键后才开始动：前 0.4 秒停在从臂对应的姿态，再用 1.5 秒过渡到计划动作
            from .teleop import map_follower_to_leader
            cur = {s.servo_id: s.position for s in rig.bus.read_states()}
            pose0 = [map_follower_to_leader(lj, fj, cur[fj.servo_id])
                     for lj, fj in zip(rig.config.leader.joints, rig.config.joints)]
            base = motion

            def motion(t, base=base, pose0=pose0):                      # noqa: E306
                a = min(1.0, max(0.0, (t - 0.4) / 1.5))
                tgt = base(t)
                return [p * (1 - a) + q * a for p, q in zip(pose0, tgt)]
            rig.leader_arm.start_hand(motion)
        else:
            rig.arm.start_hand(motion)
        t0 = clock.now_ns() + int(0.5e9)
        if plan.bus_outage_s:
            a, b = (t0 + int(plan.bus_outage_s[0] * 1e9), t0 + int(plan.bus_outage_s[1] * 1e9))
            rig.transport.outage = lambda t, a=a, b=b: a <= t < b
        else:
            rig.transport.outage = None
        toggles = plan.grip_toggles_s if plan.grip_toggles_s is not None else (
            (1.5, 3.5, 6.0) if plan.kind == "pick_place" else ())
        self.gripper = ScriptedGripperToggle(clock, [t0 + int(x * 1e9) for x in toggles])
        return ScriptedButton(clock, [t0, t0 + int(plan.duration_s * 1e9)])


@dataclass
class AttemptRecord:
    attempt: int
    episode_id: str
    path: str
    instruction: str
    model_id: str
    verdict: str
    failed_checks: list
    warned_checks: list
    review_message: str
    qc_report: dict = field(repr=False, default_factory=dict)


@dataclass
class TaskOutcome:
    task_id: str
    accepted: bool
    attempts: list[AttemptRecord]
    accepted_path: Optional[str] = None
    replay: Optional[dict] = None


class BenchSession:
    def __init__(self, *, rig, director: Director, operator, store_dir: Path, operator_id: str,
                 qc_config: Optional[ArmQCConfig] = None, sync_measured: Optional[dict] = None, soft_stop=None,
                 wall_time: Callable[[], str] = utc_now_iso) -> None:
        self.rig, self.director, self.operator = rig, director, operator
        self.store = Path(store_dir)
        self.operator_id = operator_id
        self.qc_config = qc_config or ArmQCConfig()
        self.sync_measured = sync_measured or {}
        self.soft_stop = soft_stop
        self.wall_time = wall_time
        self.log: list[dict] = []
        self._fingerprints: dict[str, str] = {}
        self._counter = 0

    def measure_sync(self, duration_s: float = 4.0) -> dict:
        """开工前实测一次同步误差，之后每一条的元数据都带上这次的结果。"""
        self.sync_measured = measure_sync(self.rig.fresh_cameras(), self.rig.clock, duration_s=duration_s,
                                          wall_time=self.wall_time)
        return self.sync_measured

    def _qc(self, ep: af.ArmEpisode, task: TaskSpec) -> dict:
        hits = []
        fp = af.arm_trajectory_fingerprint(ep)
        if fp and fp in self._fingerprints and ep.manifest.mode == "teach":
            hits.append({"kind": "trajectory", "episode_id": self._fingerprints[fp]})
        report = run_arm_qc(ep, self.qc_config, ArmQCContext(
            task_id=task.task_id, operator_id=self.operator_id, expected_duration_s=task.duration_s,
            duplicate_hits=hits, episode_wall_time=ep.manifest.started_at))
        if fp and report["verdict"] == "passed" and ep.manifest.mode == "teach":
            self._fingerprints[fp] = ep.manifest.episode_id
        return report

    def run_task(self, task: TaskSpec, *, replay: bool = True) -> TaskOutcome:
        attempts: list[AttemptRecord] = []
        outcome = TaskOutcome(task.task_id, False, attempts)
        for attempt in range(1, self.director.max_attempts + 1):
            ins = self.director.instruct(task, attempt)
            self._counter += 1
            episode_id = f"{task.task_id}-{self._counter:03d}"
            button = self.operator.prepare(ins, attempt)
            meta = EpisodeMeta(episode_id=episode_id, task_id=task.task_id, instruction=ins.text,
                               agent={**ins.agent_info(), "caption": self.director.caption()},
                               operator_id=self.operator_id, scene_type=task.scene_type,
                               sync_measured=self.sync_measured)
            if getattr(self.rig, "teleop", None) is not None:
                kb = getattr(self.operator, "keyboard_gripper", False)
                path = self.rig.teleop.teleop(self.store / episode_id, meta, button, soft_stop=self.soft_stop,
                                              gripper=getattr(self.operator, "gripper", None) if kb else None,
                                              current=getattr(self.rig, "current", None))
            else:
                path = self.rig.teach.teach(self.store / episode_id, meta, button,
                                            gripper=getattr(self.operator, "gripper", None))
            ep = af.load_arm_episode(path, verify_checksums=True)
            report = self._qc(ep, task)
            review: Review = self.director.review(report, attempt)
            (path / "qc_report.json").write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8")
            attempts.append(AttemptRecord(attempt, episode_id, str(path), ins.text, ins.model_id, report["verdict"],
                                          report["failed_checks"], report["warned_checks"], review.message, report))
            if review.accepted:
                outcome.accepted, outcome.accepted_path = True, str(path)
                if replay:
                    outcome.replay = self._replay(ep, task, ins, episode_id)
                break
            if not review.retry:
                break
        self.log.append({"task_id": task.task_id, "accepted": outcome.accepted,
                         "attempts": [{k: v for k, v in a.__dict__.items() if k != "qc_report"} for a in attempts],
                         "replay": outcome.replay})
        (self.store / "session.json").write_text(json.dumps(self.log, indent=1, ensure_ascii=False), encoding="utf-8")
        return outcome

    def _replay(self, taught: af.ArmEpisode, task: TaskSpec, ins: Instruction, episode_id: str) -> dict:
        rid = f"{episode_id}-replay"
        meta = EpisodeMeta(episode_id=rid, task_id=task.task_id, instruction=ins.text,
                           agent={**ins.agent_info(), "caption": self.director.caption()}, operator_id=self.operator_id,
                           scene_type=task.scene_type, mode="replay", replay_of=episode_id,
                           sync_measured=self.sync_measured)
        result: ReplayResult = self.rig.teach.replay(self.store / rid, meta, taught, soft_stop=self.soft_stop,
                                                     current=getattr(self.rig, "current", None))
        if result.aborted:
            self.director.speaker.say(f"重放被停止（{result.aborted.get('cause')}），机械臂扭矩已关闭，请先检查。")
        rep_report = self._qc(af.load_arm_episode(result.path, verify_checksums=True), task)
        (result.path / "qc_report.json").write_text(json.dumps(rep_report, indent=1, ensure_ascii=False),
                                                    encoding="utf-8")
        return {"episode_id": rid, "path": str(result.path), "rms_error_ticks": result.rms_error_ticks,
                "max_error_ticks": result.max_error_ticks, "aborted": result.aborted, "verdict": rep_report["verdict"],
                "failed_checks": rep_report["failed_checks"]}
