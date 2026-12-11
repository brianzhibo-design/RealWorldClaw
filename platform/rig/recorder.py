"""录制器：定频读舵机总线，轮询两路相机和力传感器，所有时间戳来自同一个时钟，写成 `rwc-arm-episode/0.1` 采集包。

时间戳约定：
- 舵机：一次总线读取前后各取一次时钟，记中点；读耗时记在 `bus_read_us` 列，也汇总进 manifest.recording；
- 相机：帧到达主机时的时钟（含未知的曝光与传输延迟，要靠 `screen_clock` 实测）；
- 力传感器：样本到达主机时的时钟。
"""

from __future__ import annotations

import csv
import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional

import numpy as np

from api.collection import arm_format as af
from api.collection.episode_format import sha256_file

from .config import RigConfig
from .devices import VideoSink


@dataclass
class EpisodeMeta:
    episode_id: str
    task_id: str
    instruction: str                 # agent 的指令原文，同时是任务标签
    agent: dict
    operator_id: str
    scene_type: str = "bench"
    mode: str = "teach"
    replay_of: Optional[str] = None
    privacy: dict = field(default_factory=lambda: {"audio": False, "face_check": "not_performed"})
    sync_measured: dict = field(default_factory=dict)


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _pct(values: list[float], q: float) -> Optional[float]:
    return round(float(np.quantile(values, q)), 1) if values else None


class EpisodeRecorder:
    def __init__(self, config: RigConfig, bus, cameras: dict, force, clock, *,
                 sink_factory: Callable[..., VideoSink], wall_time: Callable[[], str] = utc_now_iso) -> None:
        self.config = config
        self.bus = bus
        self.cameras = cameras                       # 名字 → Camera
        self.force = force                           # 或 None
        self.clock = clock
        self.sink_factory = sink_factory
        self.wall_time = wall_time
        self.events: list[dict] = []
        self.last_states: list = []                  # 最近一次总线读数（保护判据用）
        self.recording_extra: dict = {}              # 并入下一条 manifest.recording；写完清空
        self.goal_cmd: dict[int, int] = {}           # 当前发给舵机的目标位置命令（刻度），由示教/重放更新
        self.goal_ids: list[int] = []                # 这一条要记录命令列的舵机 ID；录完清空

    def add_event(self, kind: str, detail: Optional[dict] = None) -> None:
        self.events.append({"t_ns": int(self.clock.now_ns()), "kind": kind, "detail": detail or {}})

    def record(self, out_dir: Path, meta: EpisodeMeta, *, duration_s: Optional[float] = None,
               stop: Optional[Callable[[], bool]] = None, on_tick: Optional[Callable[[int], None]] = None) -> Path:
        """录一条。`duration_s` 或 `stop()` 任一满足就结束。返回采集包目录。"""
        if duration_s is None and stop is None:
            raise ValueError("record needs duration_s or stop")
        cfg = self.config
        force = self.force
        if force is not None and not getattr(force, "present", True):
            force = None                       # 夹爪模块拔下（读不到设备）：这一条没有力通道，不报错
        out_dir = Path(out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        names = cfg.joint_names()
        goal_ids = list(self.goal_ids)
        id_to_name = {j.servo_id: j.name for j in cfg.joints}
        goal_names = [id_to_name[i] for i in goal_ids if i in id_to_name]
        cols = (["t_ns"] + [c for n in names for c in af.joint_columns(n)] + [af.current_column(n) for n in names]
                + [af.goal_column(n) for n in goal_names] + ["bus_read_us"])
        rows: list[list[int]] = []
        frames: dict[str, list[tuple[int, int]]] = {c: [] for c in self.cameras}
        sinks: dict[str, VideoSink] = {}
        for cam_name, cam in self.cameras.items():
            sinks[cam_name] = self.sink_factory(cfg_camera(cfg, cam_name), out_dir / f"{cam_name}.mp4")
        force_rows: list[tuple[int, int, float]] = []
        order = [j.servo_id for j in cfg.joints]
        period = int(1e9 / cfg.sample_hz)
        read_us: list[float] = []
        incomplete = 0
        overruns = 0
        errors_before = getattr(self.bus, "error_count", 0)

        for cam in self.cameras.values():
            cam.start()
        if force is not None:
            force.start()
        started_wall = self.wall_time()
        t_start = self.clock.now_ns()
        next_t = t_start
        self.add_event("record_start", {"mode": meta.mode})
        while True:
            now = self.clock.now_ns()
            if stop is not None and stop():
                break
            if duration_s is not None and (now - t_start) >= duration_s * 1e9:
                break
            t0 = self.clock.now_ns()
            states = self.bus.read_states()
            self.last_states = states
            t1 = self.clock.now_ns()
            if {s.servo_id: s for s in states}.keys() == set(order):
                by_id = {s.servo_id: s for s in states}
                row = [(t0 + t1) // 2]
                for sid in order:
                    s = by_id[sid]
                    row += [s.position, s.load, s.temperature_c]
                row += [by_id[sid].current_raw for sid in order]
                row += [int(self.goal_cmd.get(i, -1)) for i in goal_ids if i in id_to_name]
                row.append(int((t1 - t0) // 1000))
                rows.append(row)
                read_us.append(float(row[-1]))
            else:
                incomplete += 1
            for cam_name, cam in self.cameras.items():
                for fr in cam.poll(t1):
                    frames[cam_name].append((fr.index, fr.t_ns))
                    sinks[cam_name].write(fr)
            if force is not None:
                for s in force.poll(t1):
                    force_rows.append((s.t_ns, s.raw, s.force_n))
            if on_tick is not None:
                on_tick(t1)
            next_t += period
            if next_t < self.clock.now_ns():                  # 来不及了：跳过错过的节拍，不追赶
                overruns += 1
                next_t = self.clock.now_ns()
            self.clock.sleep_until(next_t)
        self.add_event("record_end")
        for cam in self.cameras.values():
            cam.stop()
        if force is not None:
            force.stop()
        frame_counts = {c: s.close() for c, s in sinks.items()}

        # —— 写文件 ——
        with (out_dir / af.JOINTS_NAME).open("w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(cols)
            w.writerows(rows)
        for cam_name, items in frames.items():
            with (out_dir / f"{cam_name}_frames.csv").open("w", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                w.writerow(["frame_index", "t_ns"])
                w.writerows(items)
        if force is not None:
            with (out_dir / af.FORCE_NAME).open("w", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                w.writerow(["t_ns", "raw", "force_n"])
                w.writerows([(t, raw, f"{n:.6g}") for t, raw, n in force_rows])
        calibration = cfg.calibration()
        (out_dir / af.CALIBRATION_NAME).write_text(json.dumps(calibration, indent=2), encoding="utf-8")
        (out_dir / af.EVENTS_NAME).write_text(json.dumps(self.events, indent=1), encoding="utf-8")
        self.events = []                        # 下一条从空开始；录制前加的事件（如示教前关扭矩）已随本条写出

        duration = (rows[-1][0] - rows[0][0]) / 1e9 if len(rows) >= 2 else 0.0
        stats = {
            "joint_rows": len(rows),
            "joint_rate_hz_measured": round((len(rows) - 1) / duration, 3) if duration else None,
            "bus_read_us": {"p50": _pct(read_us, 0.5), "p95": _pct(read_us, 0.95),
                            "max": max(read_us) if read_us else None},
            "incomplete_reads": incomplete, "bus_errors": getattr(self.bus, "error_count", 0) - errors_before,
            "loop_overruns": overruns, "frames_written": frame_counts, **self.recording_extra,
        }
        self.recording_extra = {}
        self.goal_ids, self.goal_cmd = [], {}
        manifest = {
            "schema_version": af.ARM_SCHEMA_VERSION, "episode_id": meta.episode_id, "task_id": meta.task_id,
            "instruction": meta.instruction, "agent": meta.agent, "module_id": cfg.module_id,
            "bench_id": cfg.bench_id, "device_model": "core-arm-bench", "software_version": cfg.software_version,
            "operator_id": meta.operator_id, "scene_type": meta.scene_type, "started_at": started_wall,
            "duration_s": round(duration, 3), "mode": meta.mode, "replay_of": meta.replay_of,
            "joints": [{"name": j.name, "servo_id": j.servo_id, "kind": j.kind} for j in cfg.joints],
            "cameras": {c.name: {"fps": c.fps, "width": c.width, "height": c.height,
                                 "primary": c.name == cfg.primary_camera().name} for c in cfg.cameras
                        if c.name in self.cameras},
            "streams": {"joints": {"rate_hz": cfg.sample_hz},
                        **{c.name: {"rate_hz": c.fps} for c in cfg.cameras if c.name in self.cameras},
                        **({"force": {"rate_hz": cfg.force.rate_hz}} if force is not None else {})},
            "module_kind": cfg.module_kind, "config_status": cfg.config_status, "goal_joints": goal_names,
            "current_unit": {"ma_per_lsb": cfg.current_ma_per_lsb, "verified": cfg.current_unit_verified},
            "calibration_id": calibration["calibration_id"], "consent_version": cfg.consent_version,
            "privacy": meta.privacy, "sync_measured": meta.sync_measured, "recording": stats,
            "clock": {"source": "host monotonic", "unit": "ns"},
        }
        files = {}
        for p in sorted(out_dir.iterdir()):
            if p.is_file() and p.name != af.MANIFEST_NAME and not p.name.startswith("."):
                files[p.name] = {"sha256": sha256_file(p), "size_bytes": p.stat().st_size}
        manifest["files"] = files
        (out_dir / af.MANIFEST_NAME).write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
        return out_dir


def cfg_camera(config: RigConfig, name: str):
    for c in config.cameras:
        if c.name == name:
            return c
    raise KeyError(name)
