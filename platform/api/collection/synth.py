"""按 `rwc-episode/0.1`（格式说明见 `docs/specs/rwc-episode-format.zh.md`）合成采集包，可注入受控缺陷。

用于端到端测试和联调，不是真实数据。合成的运动在物理上自洽：位姿的姿态由一条平滑的角速度曲线
积分得到，传感板和手机的陀螺仪读数就是这条角速度曲线，所以“手机与传感板时钟对齐”这类质检项
在合成数据上有意义。视频是只有容器结构的占位 MP4（不可解码）。

时间模型与规格一致：视频帧、位姿、手机惯性数据直接打在手机单调时钟上；开度、力、传感板惯性数据、
同步灯事件先在传感板时钟上打 `t_mcu_us`，再按 `t_ns = a × t_mcu_us × 1000 + b` 换算。

文件名、列名全部取自 episode_format，格式变化时这里跟着变。
"""

from __future__ import annotations

import csv
import json
import shutil
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import numpy as np

from . import episode_format as fmt
from .mp4probe import write_stub_mp4


@dataclass
class Defects:
    """可注入的缺陷。默认全部关闭，生成的是一个能通过质检的采集包。"""

    drop_video_frames: float = 0.0          # 丢帧比例（成段丢，模拟卡顿）
    drop_samples: dict = field(default_factory=dict)   # 例如 {"imu": 0.05}
    shuffle_timestamps: Optional[str] = None            # 让某一路出现时间戳乱序，例如 "imu"
    sync_offset_ms: float = 0.0             # 时钟拟合的 b 偏了这么多：传感板数据整体相对视频 / 位姿错开
    sync_method_disagreement_ms: float = 0.0   # 采集端三种对时方法之间的分歧
    sync_residual_ms: float = 0.4           # 采集端自报的时钟拟合残差
    tamper_board_timestamps_ms: float = 0.0    # 改了 t_ns 却没改 t_mcu_us（与声明的拟合不符）
    tracking_lost_ratio: float = 0.0
    missing_file: Optional[str] = None      # 不写某个文件，例如 "force.csv"
    low_rate: dict = field(default_factory=dict)       # 例如 {"imu": 50.0}
    low_resolution: bool = False            # 视频只有 1280x720
    corrupt_after_manifest: Optional[str] = None        # 写完 manifest 后再改动某个文件（校验和不符）
    no_sync_events: bool = False
    no_consent: bool = False
    face_unblurred: bool = False            # 检出人脸但没有打码
    device_quality: dict = field(default_factory=dict)  # 覆盖 quality.json 里的指标，例如 {"force_zero_drift_n": 0.3}


@dataclass
class SynthSpec:
    episode_id: str
    task_id: str
    device_id: str
    operator_id: str
    device_model: str = "claw-1"
    firmware_version: str = "0.1.0"
    app_version: str = "0.1.0"
    scene_type: str = "kitchen"
    calibration_id: str = "c0ffee000001"
    duration_s: float = 20.0
    seed: int = 0                           # 决定运动轨迹
    video_seed: Optional[int] = None        # 决定视频字节，默认与 seed 相同
    t0_ns: int = 1_000_000_000_000          # 手机单调时钟上的起点
    video_fps: int = 60
    video_size: tuple = (1920, 1440)
    pose_hz: float = 60.0
    gripper_hz: float = 200.0
    force_hz: float = 200.0
    imu_hz: float = 208.0
    phone_imu_hz: float = 100.0
    with_phone_imu: bool = True
    with_quality_json: bool = True
    phone_tier: str = "A"
    defects: Defects = field(default_factory=Defects)


MCU_BOOT_LEAD_S = 5.0        # 传感板比采集早上电这么久
CLOCK_RATE = 1.00001         # 拟合系数 a：传感板晶振比手机时钟慢 10 ppm


def _angular_velocity(t: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    """平滑的机体系角速度（rad/s），三个轴各由几条正弦叠加。"""
    omega = np.zeros((t.size, 3))
    for axis in range(3):
        for _ in range(3):
            amp = rng.uniform(0.2, 0.6)
            freq = rng.uniform(0.2, 1.2)
            phase = rng.uniform(0, 2 * np.pi)
            omega[:, axis] += amp * np.sin(2 * np.pi * freq * t + phase)
    return omega


def _integrate_quaternions(omega: np.ndarray, dt: float) -> np.ndarray:
    """q_{k+1} = q_k ⊗ exp(ω dt / 2)，四元数顺序 (x, y, z, w)，Hamilton 约定。"""
    q = np.zeros((omega.shape[0], 4))
    q[0] = (0.0, 0.0, 0.0, 1.0)
    speed = np.linalg.norm(omega, axis=1)
    axis = omega / np.where(speed[:, None] == 0, 1.0, speed[:, None])
    half = speed * dt / 2
    dq = np.concatenate([axis * np.sin(half)[:, None], np.cos(half)[:, None]], axis=1)
    for k in range(omega.shape[0] - 1):
        x1, y1, z1, w1 = q[k]
        x2, y2, z2, w2 = dq[k]
        q[k + 1] = (
            w1 * x2 + x1 * w2 + y1 * z2 - z1 * y2,
            w1 * y2 - x1 * z2 + y1 * w2 + z1 * x2,
            w1 * z2 + x1 * y2 - y1 * x2 + z1 * w2,
            w1 * w2 - x1 * x2 - y1 * y2 - z1 * z2,
        )
        q[k + 1] /= np.linalg.norm(q[k + 1])
    return q


def _sample_times(duration_s: float, rate_hz: float, drop_ratio: float, rng: np.random.Generator) -> np.ndarray:
    """返回相对起点的采样时刻（秒）。丢样按连续的小段丢，模拟卡顿。"""
    n = int(round(duration_s * rate_hz)) + 1
    t = np.arange(n) / rate_hz
    if drop_ratio > 0:
        keep = np.ones(n, dtype=bool)
        to_drop = int(n * drop_ratio)
        while to_drop > 0:
            run = int(min(to_drop, rng.integers(2, 6)))
            start = int(rng.integers(5, max(6, n - run - 5)))
            keep[start:start + run] = False
            to_drop -= run
        t = t[keep]
    return t


def _write_csv(path: Path, header: tuple[str, ...], rows) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(header)
        writer.writerows(rows)


def _fmt(value: float) -> str:
    return f"{value:.6f}"


def generate_episode(out_dir: str | Path, spec: SynthSpec) -> Path:
    """在 out_dir 下生成一个采集包目录，返回该目录。"""
    out = Path(out_dir)
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    d = spec.defects
    rng = np.random.default_rng(spec.seed)

    # ── 真值运动（1 kHz）────────────────────────────────
    fine_dt = 0.001
    t_fine = np.arange(0.0, spec.duration_s + 0.5, fine_dt)
    omega_fine = _angular_velocity(t_fine, rng)
    quat_fine = _integrate_quaternions(omega_fine, fine_dt)
    pos_params = [(rng.uniform(0.03, 0.10), rng.uniform(0.1, 0.4), rng.uniform(0, 2 * np.pi)) for _ in range(3)]
    width_freq = rng.uniform(0.15, 0.35)
    noise = np.random.default_rng(spec.seed + 1)

    def position(t: np.ndarray) -> np.ndarray:
        return np.stack([a * np.sin(2 * np.pi * f * t + p) for a, f, p in pos_params], axis=1)

    def quaternion(t: np.ndarray) -> np.ndarray:
        q = np.stack([np.interp(t, t_fine, quat_fine[:, i]) for i in range(4)], axis=1)
        return q / np.linalg.norm(q, axis=1, keepdims=True)

    def gyro(t: np.ndarray, sigma: float) -> np.ndarray:
        g = np.stack([np.interp(t, t_fine, omega_fine[:, i]) for i in range(3)], axis=1)
        return g + noise.normal(0, sigma, g.shape)

    def accel(t: np.ndarray) -> np.ndarray:
        q = quaternion(t)
        x, y, z, w = q[:, 0], q[:, 1], q[:, 2], q[:, 3]
        g_body = 9.81 * np.stack([2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)], axis=1)
        return g_body + noise.normal(0, 0.05, g_body.shape)

    def width(t: np.ndarray) -> np.ndarray:
        return np.clip(42.0 + 40.0 * np.sin(2 * np.pi * width_freq * t), 0.0, 85.0)

    # ── 两个时钟 ────────────────────────────────────────
    clock_a = CLOCK_RATE
    clock_b = spec.t0_ns - MCU_BOOT_LEAD_S * 1e9 + d.sync_offset_ms * 1e6

    def phone_ns(t_rel: np.ndarray) -> np.ndarray:
        return spec.t0_ns + np.round(t_rel * 1e9).astype(np.int64)

    def mcu_us(t_rel: np.ndarray) -> np.ndarray:
        return np.round((t_rel + MCU_BOOT_LEAD_S) * 1e6 / clock_a).astype(np.int64)

    def board_ns(us: np.ndarray) -> np.ndarray:
        return np.round(clock_a * (us.astype(np.float64) * 1000.0) + clock_b).astype(np.int64)

    files: dict[str, Path] = {}

    def table_path(name: str) -> Path:
        path = out / fmt.TABLE_STREAMS[name].filename
        files[path.name] = path
        return path

    # ── 视频帧（手机时钟）───────────────────────────────
    frame_t = _sample_times(spec.duration_s, d.low_rate.get(fmt.FRAMES_STREAM, spec.video_fps),
                            d.drop_video_frames, rng)
    video_w, video_h = (1280, 720) if d.low_resolution else spec.video_size
    intrinsics = (_fmt(1450.0), _fmt(1450.0), _fmt(video_w / 2), _fmt(video_h / 2))
    _write_csv(table_path(fmt.FRAMES_STREAM), ("frame_index", "t_ns", "exposure_ns", "fx", "fy", "cx", "cy"),
               ((i, int(t), 4_000_000, *intrinsics) for i, t in enumerate(phone_ns(frame_t))))
    files[fmt.VIDEO_FILENAME] = out / fmt.VIDEO_FILENAME
    write_stub_mp4(files[fmt.VIDEO_FILENAME], width=video_w, height=video_h, fps=spec.video_fps,
                   frame_count=frame_t.size, seed=spec.seed if spec.video_seed is None else spec.video_seed,
                   codec=b"hvc1")

    # ── 位姿（手机时钟，与视频同帧）──────────────────────
    pose_t = _sample_times(spec.duration_s, d.low_rate.get("pose", spec.pose_hz), d.drop_samples.get("pose", 0.0), rng)
    pos, quat = position(pose_t), quaternion(pose_t)
    tracking = np.full(pose_t.size, fmt.TRACKING_OK)
    if d.tracking_lost_ratio > 0:
        lost = int(pose_t.size * d.tracking_lost_ratio)
        tracking[pose_t.size // 3:pose_t.size // 3 + lost] = 1
    pose_stamp = phone_ns(pose_t)
    _write_csv(table_path("pose"), fmt.TABLE_STREAMS["pose"].columns, (
        (int(pose_stamp[i]), *map(_fmt, pos[i]), *map(_fmt, quat[i]), int(tracking[i])) for i in range(pose_t.size)))

    # ── 手机自带惯性数据（手机时钟，可选）────────────────
    if spec.with_phone_imu:
        phone_t = _sample_times(spec.duration_s, spec.phone_imu_hz, 0.0, rng)
        p_acc, p_gyro = accel(phone_t), gyro(phone_t, 0.01)
        phone_stamp = phone_ns(phone_t)
        _write_csv(table_path(fmt.PHONE_IMU_STREAM), fmt.TABLE_STREAMS[fmt.PHONE_IMU_STREAM].columns, (
            (int(phone_stamp[i]), *map(_fmt, p_acc[i]), *map(_fmt, p_gyro[i])) for i in range(phone_t.size)))

    # ── 夹爪开度（传感板时钟）────────────────────────────
    grip_t = _sample_times(spec.duration_s, d.low_rate.get("gripper", spec.gripper_hz),
                           d.drop_samples.get("gripper", 0.0), rng)
    grip_us = mcu_us(grip_t)
    _write_csv(table_path("gripper"), ("t_ns", "width_mm", "encoder_raw", "t_mcu_us"), (
        (int(s), _fmt(w), int(round(w / 0.0245)), int(u))
        for s, w, u in zip(board_ns(grip_us), width(grip_t), grip_us)))

    # ── 指尖法向力：夹爪合到 20 mm 以内开始受力 ──────────
    force_t = _sample_times(spec.duration_s, d.low_rate.get("force", spec.force_hz),
                            d.drop_samples.get("force", 0.0), rng)
    force_us = mcu_us(force_t)
    squeeze = np.clip(20.0 - width(force_t), 0.0, None) * 0.4
    f_left = squeeze + noise.normal(0, 0.003, force_t.size)
    f_right = squeeze * 0.95 + noise.normal(0, 0.003, force_t.size)
    _write_csv(table_path("force"), ("t_ns", "f_left_n", "f_right_n", "raw_left", "raw_right", "t_mcu_us"), (
        (int(s), _fmt(a), _fmt(b), int(round(a * 570_000)), int(round(b * 570_000)), int(u))
        for s, a, b, u in zip(board_ns(force_us), f_left, f_right, force_us)))

    # ── 传感板惯性数据 ──────────────────────────────────
    imu_t = _sample_times(spec.duration_s, d.low_rate.get("imu", spec.imu_hz), d.drop_samples.get("imu", 0.0), rng)
    imu_us = mcu_us(imu_t)
    imu_stamp = board_ns(imu_us) + int(d.tamper_board_timestamps_ms * 1e6)
    if d.shuffle_timestamps == "imu":
        for k in range(50, imu_stamp.size - 1, max(60, imu_stamp.size // 12)):
            imu_stamp[[k, k + 1]] = imu_stamp[[k + 1, k]]
    b_acc, b_gyro = accel(imu_t), gyro(imu_t, 0.005)
    _write_csv(table_path("imu"), ("t_ns", "ax", "ay", "az", "gx", "gy", "gz", "t_mcu_us"), (
        (int(imu_stamp[i]), *map(_fmt, b_acc[i]), *map(_fmt, b_gyro[i]), int(imu_us[i])) for i in range(imu_t.size)))

    # ── 同步灯：开头 16 次编码闪烁，之后每秒一次；脉宽 2 ms，两颗灯同亮 ──
    events = []
    if not d.no_sync_events:
        pulses = [(0.1 + 0.05 * k, k) for k in range(16)]
        pulses += [(1.0 + k, 16 + k) for k in range(int(spec.duration_s - 1.0))]
        for start, seq in pulses:
            for state, moment in ((1, start), (0, start + 0.002)):
                us = mcu_us(np.array([moment]))
                for led in ("A", "B"):
                    events.append((int(board_ns(us)[0]), int(us[0]), led, state, seq))
    _write_csv(table_path("sync"), fmt.TABLE_STREAMS["sync"].columns, events)

    # ── 标定 ────────────────────────────────────────────
    files[fmt.CALIBRATION_NAME] = out / fmt.CALIBRATION_NAME
    files[fmt.CALIBRATION_NAME].write_text(json.dumps({
        "calibration_id": spec.calibration_id,
        "created_at": "2026-12-01T00:00:00Z",
        "device_id": spec.device_id,
        "printer_scale": 1.002,
        "width_lut": [[0, 0.0], [816, 20.0], [1633, 40.0], [2449, 60.0], [3265, 80.0]],
        "backlash_mm": 0.12,
        "force_gain": [1.754e-6, 1.761e-6],
        "force_offset": [0.012, -0.008],
        "force_residual_n": [0.04, 0.05],
        "tip_mass_kg": 0.018,
        "R_G_B": [[1, 0, 0], [0, 1, 0], [0, 0, 1]],
        "T_G_C": [[1, 0, 0, 0.0], [0, 0.966, -0.259, 0.03], [0, 0.259, 0.966, 0.08], [0, 0, 0, 1]],
        "markers": [{"id": 0, "size_mm": 16, "position": [-0.02, 0.05, 0.0]},
                    {"id": 1, "size_mm": 16, "position": [0.02, 0.05, 0.0]}],
        "camera": {"resolution": [video_w, video_h], "rolling_shutter_ms": 5.3, "lens": "main"},
        "adc_delay_us": 900,
        "encoder_delay_us": 600,
    }, indent=2), encoding="utf-8")

    # ── 采集端质量自报 ──────────────────────────────────
    method_a, method_b, method_c = 0.3, -0.4 + d.sync_method_disagreement_ms, 0.9
    if spec.with_quality_json:
        quality = {
            "video_dropped_frames": 0, "pose_tracking_normal_ratio": float(np.mean(tracking == fmt.TRACKING_OK)),
            "pose_max_jump_mm": 6.0, "sync_disagreement_ms": round(max(method_a, method_b, method_c)
                                                                 - min(method_a, method_b, method_c), 3),
            "sync_residual_ms_rms": d.sync_residual_ms, "width_visual_residual_mm": 0.4,
            "force_zero_drift_n": 0.02, "force_saturated_ratio": 0.0, "mcu_lost_samples": 0,
            "privacy_flags": {"face_frames": 0, "screen_frames": 0},
        }
        quality.update(d.device_quality)
        files[fmt.QUALITY_NAME] = out / fmt.QUALITY_NAME
        files[fmt.QUALITY_NAME].write_text(json.dumps(quality, indent=2), encoding="utf-8")

    if d.missing_file:
        files.pop(d.missing_file).unlink()

    # ── manifest ────────────────────────────────────────
    def stream(name: str, rate: float, units: dict) -> dict:
        path = out / fmt.TABLE_STREAMS[name].filename
        columns = path.read_text(encoding="utf-8").splitlines()[0].split(",") if path.is_file() else []
        return {"file": path.name, "rate_hz": rate, "columns": columns, "units": units}

    streams = {
        fmt.VIDEO_STREAM: {"file": fmt.VIDEO_FILENAME, "frames_file": fmt.TABLE_STREAMS[fmt.FRAMES_STREAM].filename,
                           "rate_hz": spec.video_fps, "width": video_w, "height": video_h, "codec": "hevc"},
        "pose": stream("pose", spec.pose_hz, {"position": "m", "orientation": "quaternion_xyzw"}),
        "gripper": stream("gripper", spec.gripper_hz, {"width_mm": "mm", "encoder_raw": "count", "t_mcu_us": "us"}),
        "force": stream("force", spec.force_hz, {"f_left_n": "N", "f_right_n": "N", "t_mcu_us": "us"}),
        "imu": stream("imu", spec.imu_hz, {"accel": "m/s^2", "gyro": "rad/s", "t_mcu_us": "us"}),
        "sync": stream("sync", 0, {"t_ns": "ns", "t_mcu_us": "us"}),
    }
    if spec.with_phone_imu:
        streams[fmt.PHONE_IMU_STREAM] = stream(fmt.PHONE_IMU_STREAM, spec.phone_imu_hz,
                                               {"accel": "m/s^2", "gyro": "rad/s"})
    manifest = {
        "schema_version": fmt.SCHEMA_VERSION,
        "episode_id": spec.episode_id,
        "task_id": spec.task_id,
        "device_id": spec.device_id,
        "device_model": spec.device_model,
        "firmware_version": spec.firmware_version,
        "app_version": spec.app_version,
        "operator_id": spec.operator_id,
        "scene_type": spec.scene_type,
        "started_at": datetime(2026, 12, 1, 8, 0, 0, tzinfo=timezone.utc).isoformat(),
        "duration_s": round(float(frame_t[-1] - frame_t[0]), 6),
        "streams": streams,
        "calibration_id": spec.calibration_id,
        "files": {name: {"sha256": fmt.sha256_file(path), "size_bytes": path.stat().st_size}
                  for name, path in sorted(files.items())},
        "consent_version": "" if d.no_consent else "consent-2026-12",
        "privacy": {"audio": False, "face_detected": d.face_unblurred, "face_blurred": False,
                    "screen_detected": False, "location": False},
        "timebase": "phone_monotonic_ns",
        "mode": "handheld",
        "phone": {"model": "iPhone16,1", "os_version": "18.2", "tier": spec.phone_tier,
                  "video_format": f"{video_w}x{video_h}@{spec.video_fps}"},
        "gripper": {"finger_type": "standard", "pad_type": "silicone", "force_range_n": 14.7, "force_axes": 1},
        "task": {"instruction": "synthetic motion", "success": True, "objects": []},
        "sync": {"a": clock_a, "b": clock_b, "residual_ms_rms": d.sync_residual_ms,
                 "method_a_ms": method_a, "method_b_ms": method_b, "method_c_ms": method_c},
        "synthetic": True,
    }
    (out / fmt.MANIFEST_NAME).write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    if d.corrupt_after_manifest:
        with (out / d.corrupt_after_manifest).open("ab") as f:
            f.write(b"\n# tampered\n")
    return out


def repackage(src: str | Path, dst: str | Path, new_episode_id: str) -> Path:
    """把一个已有采集包原样拷贝、只换 episode_id：模拟“同一份数据换个编号再交一次”。"""
    src, dst = Path(src), Path(dst)
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst)
    manifest_path = dst / fmt.MANIFEST_NAME
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["episode_id"] = new_episode_id
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return dst
