"""采集包解析与自动质检的单元测试（不经过 HTTP）。用合成采集包逐项验证每条规则。"""

from __future__ import annotations

import json
import shutil
import subprocess

import pytest

from api.collection import episode_format as fmt
from api.collection import qc, synth
from api.collection.mp4probe import Mp4Error, probe_mp4, write_stub_mp4


def _make(tmp_path, name="ep", **kwargs):
    defects = synth.Defects(**kwargs.pop("defects", {}))
    spec = synth.SynthSpec(episode_id=name, task_id="task-1", device_id="CLAW1-0001", operator_id="op_test",
                           duration_s=kwargs.pop("duration_s", 12.0), defects=defects, **kwargs)
    return synth.generate_episode(tmp_path / name, spec)


def _qc(tmp_path, name="ep", context=None, config=None, **kwargs):
    return qc.run_qc(fmt.load_episode(_make(tmp_path, name, **kwargs)), config, context)


def _check(report, check_id):
    return next(c for c in report["checks"] if c["id"] == check_id)


# ─── 解析 ────────────────────────────────────────────────


def test_clean_episode_parses_without_issues(tmp_path):
    episode = fmt.load_episode(_make(tmp_path), verify_checksums=True)
    assert episode.issues == []
    assert episode.manifest.schema_version == "rwc-episode/0.1"
    assert set(episode.tables) == {"wrist_frames", "pose", "gripper", "force", "imu", "sync", "phone_imu"}
    assert episode.video.width == 1920 and episode.video.height == 1440 and not episode.video.has_audio
    assert episode.manifest.consent_version and episode.manifest.sync["a"] == pytest.approx(1.0, abs=1e-3)
    assert episode.device_quality["mcu_lost_samples"] == 0
    assert set(episode.tables["sync"].text["led"]) == {"0", "1"} or episode.tables["sync"].row_count > 0
    assert episode.video.frame_count == episode.tables["wrist_frames"].row_count
    assert episode.calibration["calibration_id"] == episode.manifest.calibration_id
    assert episode.tables["pose"].t_ns.dtype.kind == "i"


def test_unsupported_schema_version_is_rejected():
    with pytest.raises(fmt.FormatError):
        fmt.parse_manifest({"schema_version": "rwc-episode/9.9"})


@pytest.mark.parametrize("bad_name", ["../evil.csv", "a/b/c.csv", "/abs.csv", "a/../b.csv", "manifest.json",
                                      ".hidden", ""])
def test_manifest_with_unsafe_file_name_is_rejected(tmp_path, bad_name):
    manifest = json.loads((_make(tmp_path) / "manifest.json").read_text())
    manifest["files"][bad_name] = {"sha256": "0" * 64, "size_bytes": 1}
    with pytest.raises(fmt.FormatError):
        fmt.parse_manifest(manifest)


def test_checksum_mismatch_is_reported(tmp_path):
    path = _make(tmp_path, defects={"corrupt_after_manifest": "imu.csv"})
    codes = {i.code for i in fmt.load_episode(path, verify_checksums=True).issues}
    assert {"checksum_mismatch", "size_mismatch"} <= codes


def test_stub_mp4_roundtrip(tmp_path):
    path = tmp_path / "v.mp4"
    write_stub_mp4(path, width=1920, height=1080, fps=60, frame_count=123)
    info = probe_mp4(path)
    assert (info.width, info.height, info.frame_count) == (1920, 1080, 123)
    assert info.fps == pytest.approx(60.0)


def test_probe_rejects_non_mp4(tmp_path):
    path = tmp_path / "v.mp4"
    path.write_bytes(b"this is not a video" * 10)
    with pytest.raises(Mp4Error):
        probe_mp4(path)


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")
def test_probe_reads_a_real_h264_file(tmp_path):
    path = tmp_path / "real.mp4"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=1920x1080:rate=60",
                    "-t", "1", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(path)], check=True)
    info = probe_mp4(path)
    assert (info.width, info.height, info.frame_count) == (1920, 1080, 60)
    assert info.fps == pytest.approx(60.0)


# ─── 质检规则 ────────────────────────────────────────────


def test_clean_episode_passes_every_check(tmp_path):
    report = _qc(tmp_path)
    assert report["verdict"] == "passed"
    assert [c["status"] for c in report["checks"]] == ["pass"] * len(report["checks"])
    assert report["valid_duration_s"] == pytest.approx(12.0, abs=0.05)
    assert report["rules_version"] == qc.RULES_VERSION
    assert _check(report, "clock_alignment")["measured"]["error_ms"] < 3
    sync = _check(report, "sync")["measured"]
    assert sync["disagreement_ms"] < 5 and sync["clock_fit_max_error_ms"] < 1 and sync["led_on_events"] >= 3


@pytest.mark.parametrize("defects, failed", [
    ({"drop_video_frames": 0.05}, "rates"),
    ({"drop_samples": {"imu": 0.05}}, "rates"),
    ({"low_rate": {"imu": 50.0}}, "rates"),
    ({"shuffle_timestamps": "imu"}, "timestamps_monotonic"),
    ({"sync_offset_ms": 25.0}, "clock_alignment"),
    ({"sync_offset_ms": -25.0}, "clock_alignment"),
    ({"no_sync_events": True}, "sync"),
    ({"sync_method_disagreement_ms": 14.0}, "sync"),
    ({"tamper_board_timestamps_ms": 4.0}, "sync"),
    ({"missing_file": "force.csv"}, "completeness"),
    ({"low_resolution": True}, "video"),
    ({"tracking_lost_ratio": 0.2}, "tracking"),
    ({"no_consent": True}, "consent"),
])
def test_defect_is_rejected_for_the_right_reason(tmp_path, defects, failed):
    report = _qc(tmp_path, defects=defects)
    assert report["verdict"] == "rejected"
    assert failed in report["failed_checks"]
    assert report["valid_duration_s"] == 0.0


@pytest.mark.parametrize("defects, warned", [
    ({"sync_offset_ms": 12.5}, "clock_alignment"),
    ({"sync_offset_ms": -12.5}, "clock_alignment"),
    ({"sync_method_disagreement_ms": 7.0}, "sync"),
    ({"sync_residual_ms": 3.0}, "sync"),
    ({"tracking_lost_ratio": 0.05}, "tracking"),
    ({"face_unblurred": True}, "consent"),
    ({"device_quality": {"force_zero_drift_n": 0.3}}, "device_quality"),
])
def test_borderline_defect_goes_to_manual_review(tmp_path, defects, warned):
    report = _qc(tmp_path, defects=defects)
    assert report["verdict"] == "needs_review"
    assert warned in report["warned_checks"] and report["failed_checks"] == []
    assert report["valid_duration_s"] == 0.0


def test_small_offsets_within_spec_pass(tmp_path):
    report = _qc(tmp_path, defects={"sync_offset_ms": 5.0})
    assert report["verdict"] == "passed"
    assert _check(report, "clock_alignment")["measured"]["error_ms"] == pytest.approx(5.0, abs=2.0)


def test_optional_files_may_be_absent(tmp_path):
    report = _qc(tmp_path, with_phone_imu=False, with_quality_json=False)
    assert report["verdict"] == "passed"
    assert _check(report, "device_quality")["status"] == "skipped"
    assert _check(report, "clock_alignment")["measured"].get("phone_imu_lag_ms") is None


def test_low_tier_phone_is_rejected(tmp_path):
    assert "consistency" in _qc(tmp_path, phone_tier="C")["failed_checks"]


def test_video_with_audio_track_is_rejected(tmp_path):
    """隐私要求：不录音。manifest 声称没有音轨不算数，以视频文件里实际有没有音轨为准。"""
    import hashlib
    import struct
    path = _make(tmp_path)
    video = path / "wrist.mp4"
    data = video.read_bytes()
    moov_at = data.index(b"moov") - 4
    moov_len = struct.unpack(">I", data[moov_at:moov_at + 4])[0]
    hdlr = struct.pack(">I4sI I4s", 32, b"hdlr", 0, 0, b"soun") + b"\x00" * 12
    mdia = struct.pack(">I4s", 8 + len(hdlr), b"mdia") + hdlr
    trak = struct.pack(">I4s", 8 + len(mdia), b"trak") + mdia
    patched = (data[:moov_at] + struct.pack(">I", moov_len + len(trak)) + data[moov_at + 4:moov_at + moov_len]
               + trak + data[moov_at + moov_len:])
    video.write_bytes(patched)
    manifest = json.loads((path / "manifest.json").read_text())
    manifest["files"]["wrist.mp4"] = {"sha256": hashlib.sha256(patched).hexdigest(), "size_bytes": len(patched)}
    (path / "manifest.json").write_text(json.dumps(manifest))
    episode = fmt.load_episode(path, verify_checksums=True)
    assert episode.video.has_audio
    assert "consent" in qc.run_qc(episode)["failed_checks"]


def test_too_short_episode_is_rejected(tmp_path):
    report = _qc(tmp_path, duration_s=3.0)
    assert "duration" in report["failed_checks"]


def test_consistency_against_platform_context(tmp_path):
    context = qc.QCContext(
        task={"id": "task-1", "scene_type": "kitchen", "device_models": ["claw-1"]},
        device={"serial": "CLAW1-0001", "model": "claw-1", "calibration_id": "aaaa00000000",
                "firmware_version": "0.1.0"},
        operator_id="op_test",
    )
    assert _qc(tmp_path, "ok", context=context)["verdict"] == "passed"

    context.operator_id = "op_someone_else"
    assert "consistency" in _qc(tmp_path, "wrong-operator", context=context)["failed_checks"]

    context.operator_id = "op_test"
    context.task["scene_type"] = "warehouse"
    assert "consistency" in _qc(tmp_path, "wrong-scene", context=context)["failed_checks"]


def test_duplicate_hits_reject(tmp_path):
    context = qc.QCContext(duplicate_hits=[{"kind": "trajectory", "episode": "cep_x", "episode_id": "other"}])
    report = _qc(tmp_path, context=context)
    assert report["verdict"] == "rejected" and report["failed_checks"] == ["duplicate"]


def test_task_can_override_thresholds(tmp_path):
    config = qc.QCConfig.from_overrides({"sync_max_error_ms": 30, "sync_review_error_ms": 40, "unknown_key": 1,
                                         "min_rate_hz": {"imu": 200}})
    assert config.sync_max_error_ms == 30.0 and config.min_rate_hz["imu"] == 200.0
    assert _qc(tmp_path, config=config, defects={"sync_offset_ms": 25.0})["verdict"] == "passed"


def test_trajectory_fingerprint_survives_restamping_but_not_new_motion(tmp_path):
    a = fmt.load_episode(_make(tmp_path, "a", seed=7))
    restamped = fmt.load_episode(_make(tmp_path, "b", seed=7, t0_ns=5_000_000_000_123, video_seed=99))
    other = fmt.load_episode(_make(tmp_path, "c", seed=8))
    assert fmt.package_fingerprint(a.manifest) != fmt.package_fingerprint(restamped.manifest)
    assert fmt.trajectory_fingerprint(a) == fmt.trajectory_fingerprint(restamped)
    assert fmt.trajectory_fingerprint(a) != fmt.trajectory_fingerprint(other)


def test_report_digest_is_stable(tmp_path):
    report = _qc(tmp_path)
    assert qc.report_digest(report) == qc.report_digest(json.loads(json.dumps(report)))
