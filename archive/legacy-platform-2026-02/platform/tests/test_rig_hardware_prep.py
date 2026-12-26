"""真机前的准备：屏幕时钟显示端与靶标定位、同步不确定度、重放保护与软件停止键、大模型适配器。
都不需要硬件；大模型适配器只用注入的假传输，不发任何外部请求。"""

from __future__ import annotations

import json
import shutil
import subprocess
import urllib.request

import numpy as np
import pytest

from api.collection import arm_format as af
from api.collection.arm_qc import ArmQCContext, run_arm_qc
from rig import llm, protection, screen_clock as sc, sim
from rig.agent import Director, RecordingSpeaker, ScriptedModel, TaskSpec
from rig.clock import SimClock
from rig.config import ProtectionConfig, default_config
from rig.feetech import ServoState
from rig.recorder import EpisodeMeta
from rig.session import AttemptPlan, BenchSession, SimOperator, build_sim_rig
from rig.sync_probe import measure_sync

cv2 = pytest.importorskip("cv2")
from rig import screen_display as sd, screen_target as st  # noqa: E402


def _wall():
    return "2026-12-09T10:00:00Z"


# ─── 靶标定位 ────────────────────────────────────────────

def _scene(value, *, scale, angle, seed, shift=(320, 240), noise=6.0):
    rng = np.random.default_rng(seed)
    t = st.render_target(value)
    h, w = t.shape
    src = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
    M = cv2.getRotationMatrix2D((w / 2, h / 2), angle, scale)
    pts = cv2.transform(src[None], M)[0] + np.float32([shift[0] - w / 2, shift[1] - h / 2])
    pts += rng.normal(0, 1.0, pts.shape).astype(np.float32) * 0.3
    bg = (rng.random((480, 640)) * 60 + 80).astype(np.uint8)
    img = cv2.warpPerspective(t, cv2.getPerspectiveTransform(src, pts.astype(np.float32)), (640, 480), dst=bg,
                              borderMode=cv2.BORDER_TRANSPARENT)
    return np.clip(img * 0.8 + 20 + rng.normal(0, noise, img.shape), 0, 255).astype(np.uint8)


def test_target_is_found_and_decoded_in_a_full_camera_frame():
    ok = wrong = 0
    for i in range(40):
        rng = np.random.default_rng(100 + i)
        v = int(rng.integers(0, 2**32))
        img = _scene(v, scale=float(rng.uniform(1.0, 1.4)), angle=float(rng.uniform(-15, 15)), seed=i,
                     shift=(int(rng.integers(260, 380)), int(rng.integers(180, 300))))
        got = st.find_and_decode(img)
        ok += got == v
        wrong += got is not None and got != v
    assert ok >= 34 and wrong == 0            # 每格约 8 像素以上：绝大多数帧能读；读不出就是 None，不读成别的数


def test_target_works_in_color_frames_and_upside_down():
    v = 987_654_321
    img = _scene(v, scale=1.1, angle=0, seed=3)
    assert st.find_and_decode(np.dstack([img] * 3)) == v
    assert st.find_and_decode(img[::-1, ::-1].copy()) == v          # 转 180° 也行（校验判断方向）


def test_small_or_missing_target_returns_none_not_garbage():
    assert st.find_and_decode(np.full((480, 640), 120, np.uint8)) is None
    rng = np.random.default_rng(0)
    assert st.find_and_decode((rng.random((480, 640)) * 255).astype(np.uint8)) is None
    tiny = _scene(5, scale=0.15, angle=0, seed=1)
    assert st.find_and_decode(tiny) in (None, 5)


def test_sync_measurement_through_target_location_matches_the_strip_path():
    """相机画面是整张图时（locate=True）测得的偏差，与直接读格子（模拟相机）一致。"""
    class FullFrameCamera:
        def __init__(self, inner, clock):
            self.inner, self.clock, self.name, self.fps = inner, clock, inner.name, inner.fps

        def start(self):
            self.inner.start()

        def stop(self):
            self.inner.stop()

        def poll(self, now_ns):
            out = []
            for f in self.inner.poll(now_ns):
                if f.image is not None:
                    shown = sc.decode(f.image)
                    f.image = _scene(shown, scale=1.2, angle=3, seed=f.index % 7)
                out.append(f)
            return out

    rig = build_sim_rig()
    cams = {n: FullFrameCamera(c, rig.clock) for n, c in rig.fresh_cameras().items()}
    s = measure_sync(cams, rig.clock, duration_s=4.0, wall_time=_wall, locate=True)
    assert s["usable"] and s["cameras"]["wrist"]["offset_ms"] == pytest.approx(3.4, abs=0.8)
    assert s["cameras"]["overview"]["offset_ms"] == pytest.approx(4.2, abs=0.8)


def test_outlier_readings_are_discarded():
    from rig.devices import Frame
    frames = [Frame("c", i, int((1000 + i * 33) * 1e6) + 3_000_000, sc.render(1000 + i * 33)) for i in range(60)]
    frames[10].image = sc.render(1000 + 10 * 33 + 400)               # 一个读错的帧：偏 400 ms
    r = sc.measure_camera("c", frames)
    # 3 ms 偏差减去 0.5 ms 区间中点修正
    assert r.outliers_rejected == 1 and r.offset_ms == pytest.approx(2.5, abs=0.2)


# ─── 不确定度 ────────────────────────────────────────────

def test_uncertainty_is_written_and_display_latency_is_stated_as_assumed():
    rig = build_sim_rig(camera_defects={"wrist": sim.SimCameraDefects(bias_ms=3, display_latency_ms=10),
                                        "overview": sim.SimCameraDefects(bias_ms=3, display_latency_ms=10)})
    s = measure_sync(rig.fresh_cameras(), rig.clock, wall_time=_wall,
                     display={"refresh_hz": 60.0, "link_uncertainty_ms": 0.4}, display_latency_bound_ms=35.0)
    u = s["uncertainty_ms"]
    assert s["display_latency_included"] is False
    assert u["display_latency_bound"] == 35.0 and u["display_latency_bound_is_assumed"] is True
    assert u["refresh_quantization"] == pytest.approx(8.333, abs=0.01) and u["display_link"] == 0.4
    assert u["statistical"] is not None and u["statistical"] < 0.2
    lo, hi = u["bias_range_ms"]["wrist"]
    assert lo == pytest.approx(13 - 35, abs=0.7) and hi == pytest.approx(13, abs=0.7)
    assert -35 + 13 <= 3 <= 13 + 1                                   # 真偏差 3 ms 落在区间里
    assert s["inter_camera_ms"] == pytest.approx(0, abs=0.8)         # 两路共有的显示延迟互相抵消


def test_uncertainty_fields_are_none_when_the_display_did_not_report():
    rig = build_sim_rig()
    s = measure_sync(rig.fresh_cameras(), rig.clock, wall_time=_wall)
    assert s["uncertainty_ms"]["refresh_quantization"] is None and s["uncertainty_ms"]["display_link"] is None
    assert s["display"] is None


def test_qc_exposes_the_uncertainty_next_to_the_verdict(tmp_path):
    rig = build_sim_rig()
    rig.arm.start_hand(sim.wipe_motion(6))
    sync = measure_sync(rig.fresh_cameras(), rig.clock, wall_time=_wall)
    rig.arm.start_hand(sim.wipe_motion(6))
    path = rig.recorder.record(tmp_path / "e", EpisodeMeta("e", "t", "擦", {"model_id": "m"}, "op",
                                                          sync_measured=sync), duration_s=5)
    rep = run_arm_qc(af.load_arm_episode(path), context=ArmQCContext(task_id="t", episode_wall_time=_wall()))
    check = next(c for c in rep["checks"] if c["id"] == "sync")
    assert check["measured"]["uncertainty_ms"]["display_latency_bound"] == 35.0


# ─── 显示端 ──────────────────────────────────────────────

@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_browser_encoding_matches_python_and_page_script_parses(tmp_path):
    vals = [0, 1, 999, 123456789, 2**32 - 1, 3_000_000_000]
    js = sd.JS_ENCODE + f"\nconsole.log(JSON.stringify({json.dumps(vals)}.map(encodeCells)));"
    out = subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True).stdout
    assert [list(c) for c in json.loads(out)] == [sc.encode_cells(v) for v in vals]
    script = sd.page_html().split("<script>")[1].split("</script>")[0]
    (tmp_path / "page.js").write_text(script)
    assert subprocess.run(["node", "--check", str(tmp_path / "page.js")], capture_output=True).returncode == 0


def test_display_server_serves_clock_and_collects_page_reports():
    clock = SimClock()
    server = sd.ScreenClockServer(clock, stale_s=5.0)
    server.start()
    try:
        assert server.display_stats() is None and not server.wait_for_page(0.2)
        page = urllib.request.urlopen(server.url, timeout=5).read().decode()
        assert "requestAnimationFrame" in page and "/now" in page
        assert int(urllib.request.urlopen(server.url + "now", timeout=5).read()) == clock.now_ns()
        req = urllib.request.Request(server.url + "report", method="POST",
                                     data=json.dumps({"refresh_hz": 59.94, "link_uncertainty_ms": 0.31,
                                                      "width": 1920, "height": 1080, "dpr": 2}).encode())
        urllib.request.urlopen(req, timeout=5).read()
        stats = server.display_stats()
        assert stats["refresh_hz"] == 59.94 and stats["link_uncertainty_ms"] == 0.31 and server.wait_for_page(1)
        with pytest.raises(Exception):
            urllib.request.urlopen(server.url + "nothing", timeout=5)
    finally:
        server.stop()


# ─── 保护 ────────────────────────────────────────────────

def _states(load=0, n=6):
    return [ServoState(i + 1, 2048, load, 30) for i in range(n)]


def test_ina226_register_conversion():
    assert protection.ina226_current_ma(0x0200, 0.01) == pytest.approx(512 * 2.5e-6 / 0.01 * 1000)   # 128 mA
    assert protection.ina226_current_ma(0xFFFF, 0.01) == pytest.approx(-0.25)                       # 负数补码
    assert protection.ina226_bus_voltage_v(0x2580) == pytest.approx(0x2580 * 1.25e-3)
    s = protection.Ina226Sensor(lambda reg: 0x0200, 0.01)
    assert s.poll_ma() == pytest.approx(128.0)
    assert protection.Ina226Sensor(lambda reg: (_ for _ in ()).throw(OSError()), 0.01).poll_ma() is None
    class FakeI2C:                                                       # 寄存器 16 位、高字节在前
        def read_reg(self, reg, n=1):
            assert (reg, n) == (protection.INA226_REG_SHUNT, 2)
            return bytes([0x02, 0x00])
    ina = protection.Ina226Sensor.from_i2c("/dev/i2c-x", 0x40, 0.01, device=FakeI2C())
    assert ina.poll_ma() == pytest.approx(128.0)


def test_total_current_limit_sits_between_peak_and_supply():
    """依据（设计值、待实测）：夹爪限力后峰值约 5.5 A，电源 6.67 A，保险 7.5 A，正常平均 2–3 A。"""
    limit = default_config().protection.current_limit_ma
    assert 5500 < limit < 6670 < 7500
    assert default_config().protection.shunt_ohm == 0.01                  # 标 R010 的模块


def test_guard_needs_consecutive_samples_and_resets():
    cfg = default_config()
    g = protection.ReplayGuard(cfg.protection, cfg.load_mask, cfg.joints)
    hi = cfg.protection.load_limit_fraction * cfg.load_mask
    assert g.check(_states(int(hi) + 5)) is None and g.check(_states(int(hi) + 5)) is None
    assert g.check(_states(10)) is None                                  # 中间正常一次，计数清零
    assert g.check(_states(int(hi) + 5)) is None and g.check(_states(int(hi) + 5)) is None
    trip = g.check(_states(int(hi) + 5))
    assert trip and trip.cause == "load" and trip.detail["joint"] == "s1" and trip.detail["limit"] == int(hi)


def test_guard_current_limit_missing_sensor_and_disabled():
    cfg = default_config()
    vals = iter([cfg.protection.current_limit_ma + 500] * 10)
    class Cur:                                                           # noqa: E306
        def poll_ma(self):
            return next(vals)
    g = protection.ReplayGuard(cfg.protection, cfg.load_mask, cfg.joints, current=Cur())
    trips = [g.check(_states()) for _ in range(3)]
    limit = cfg.protection.current_limit_ma
    assert trips[:2] == [None, None] and trips[2].cause == "current" and trips[2].detail["limit_ma"] == limit

    class Missing:
        def poll_ma(self):
            return None
    g2 = protection.ReplayGuard(cfg.protection, cfg.load_mask, cfg.joints, current=Missing())
    assert [g2.check(_states()) for _ in range(9)] == [None] * 9
    assert g2.check(_states()).cause == "sensor_missing"
    off = ProtectionConfig(enabled=False)
    assert protection.ReplayGuard(off, 1023, cfg.joints).check(_states(1000)) is None


def _taught(rig, tmp_path):
    op = SimOperator(rig, [AttemptPlan(kind="pick_place")])
    meta = EpisodeMeta("t1", "task-1", "i", {"model_id": "m"}, "op")
    return af.load_arm_episode(rig.teach.teach(tmp_path / "t1", meta, op.prepare(None, 1)))


def _replay(rig, taught, tmp_path, **kw):
    return rig.teach.replay(tmp_path / "r", EpisodeMeta("r", "task-1", "i", {"model_id": "m"}, "op"), taught, **kw)


def test_blocked_joint_during_replay_stops_and_turns_torque_off(tmp_path):
    rig = build_sim_rig()
    taught = _taught(rig, tmp_path)
    t = rig.clock.now_ns()
    rig.arm.obstruct = {2: (t + int(4e9), t + int(30e9))}              # 重放 4 秒后第 2 个舵机被卡住
    res = _replay(rig, taught, tmp_path)
    assert res.aborted and res.aborted["cause"] == "load" and res.aborted["joint"] == "s2"
    assert rig.arm.torque is False and rig.transport.torque_log[-1][1] is False
    rep = af.load_arm_episode(res.path, verify_checksums=True)
    kinds = [e["kind"] for e in rep.events]
    assert "protection_stop" in kinds and kinds.index("protection_stop") < kinds.index("record_end")
    assert rep.manifest.duration_s < 5.5                                # 提前结束，没有跑完整段
    prot = rep.manifest.recording["protection"]
    assert prot["tripped"]["cause"] == "load" and prot["load_unit_verified"] is False
    report = run_arm_qc(rep, context=ArmQCContext(task_id="task-1"))
    assert "protection" in report["failed_checks"] and report["verdict"] == "rejected"


def test_current_surge_during_replay_stops(tmp_path):
    rig = build_sim_rig(with_current=True)
    taught = _taught(rig, tmp_path)
    t = rig.clock.now_ns()
    rig.current.surge = (t + int(3e9), t + int(30e9))
    rig.current.surge_ma = rig.config.protection.current_limit_ma + 1500
    res = _replay(rig, taught, tmp_path, current=rig.current)
    assert res.aborted and res.aborted["cause"] == "current" and rig.arm.torque is False


def test_soft_stop_key_stops_replay(tmp_path):
    rig = build_sim_rig()
    taught = _taught(rig, tmp_path)
    res = _replay(rig, taught, tmp_path, soft_stop=protection.ScriptedStop(rig.clock, rig.clock.now_ns() + int(3e9)))
    assert res.aborted["cause"] == "soft_stop" and rig.arm.torque is True
    kinds = [e["kind"] for e in af.load_arm_episode(res.path).events]
    assert "soft_stop" in kinds and "torque_off" not in kinds and "protection_stop" not in kinds
    real = protection.SoftStop()
    assert not real.is_set()
    real.trigger("test")
    assert real.is_set() and real.reason == "test"


def test_normal_replay_is_not_interrupted_and_records_the_limits(tmp_path):
    rig = build_sim_rig(with_current=True)
    taught = _taught(rig, tmp_path)
    res = _replay(rig, taught, tmp_path, current=rig.current)
    assert res.aborted is None and rig.arm.torque is True
    prot = af.load_arm_episode(res.path).manifest.recording["protection"]
    assert prot["tripped"] is None and prot["samples_checked"] > 300 and prot["max_load_seen"] < prot["load_limit_raw"]
    assert prot["max_current_ma_seen"] < rig.config.protection.current_limit_ma


def test_session_tells_the_operator_when_replay_is_stopped(tmp_path):
    rig = build_sim_rig()
    speaker = RecordingSpeaker()
    director = Director(ScriptedModel(), speaker)
    session = BenchSession(rig=rig, director=director, operator=SimOperator(rig, [AttemptPlan()]),
                           store_dir=tmp_path / "eps", operator_id="op", wall_time=_wall)
    rig.recorder.wall_time = _wall
    session.measure_sync()
    session.soft_stop = protection.SoftStop()
    original = rig.teach.replay

    def replay_then_stop(*a, **kw):
        session.soft_stop.trigger("button")
        return original(*a, **kw)
    rig.teach.replay = replay_then_stop
    out = session.run_task(TaskSpec("w", "wipe", "擦桌子", duration_s=(4, 60)))
    assert out.accepted and out.replay["aborted"]["cause"] == "soft_stop" and out.replay["verdict"] == "rejected"
    assert any("重放被停止" in s for s in speaker.spoken)


# ─── 大模型适配器（只用假传输，不联网）─────────────────────────

class _Fake:
    def __init__(self, status=200, body=None):
        self.status, self.body, self.requests = status, body, []

    def __call__(self, url, headers, body, timeout):
        self.requests.append((url, headers, json.loads(body), timeout))
        return self.status, json.dumps(self.body).encode()


def test_anthropic_adapter_builds_the_request_and_parses_text():
    fake = _Fake(body={"content": [{"type": "text", "text": "请演示擦桌子。"}, {"type": "tool_use", "id": "x"}]})
    m = llm.AnthropicModel("model-x", api_key="k-secret", transport=fake)
    assert m.complete("系统", "用户") == "请演示擦桌子。"
    url, headers, body, _ = fake.requests[0]
    assert url == "https://api.anthropic.com/v1/messages"
    assert headers["x-api-key"] == "k-secret" and headers["anthropic-version"] == "2023-06-01"
    assert body["model"] == "model-x" and body["system"] == "系统" and body["messages"] == [
        {"role": "user", "content": "用户"}] and body["max_tokens"] > 0


def test_openai_compatible_adapter_builds_the_request_and_parses_text():
    fake = _Fake(body={"choices": [{"message": {"content": "  请重来一次。 "}}]})
    m = llm.OpenAICompatModel("some-cn-model", base_url="https://api.example.cn/v1/", api_key="k-secret",
                              transport=fake)
    assert m.complete("系统", "用户") == "请重来一次。"
    url, headers, body, _ = fake.requests[0]
    assert url == "https://api.example.cn/v1/chat/completions" and headers["authorization"] == "Bearer k-secret"
    assert body["messages"] == [{"role": "system", "content": "系统"}, {"role": "user", "content": "用户"}]
    parts = _Fake(body={"choices": [{"message": {"content": [{"text": "甲"}, {"text": "乙"}]}}]})
    m2 = llm.OpenAICompatModel("m", base_url="https://h/v1", api_key="k", transport=parts)
    assert m2.complete("s", "u") == "甲乙"


def test_adapters_refuse_to_start_without_model_or_key(monkeypatch):
    monkeypatch.delenv("RWC_LLM_API_KEY", raising=False)
    with pytest.raises(llm.ModelConfigError):
        llm.AnthropicModel("model-x")                                    # 没密钥：不会发请求
    with pytest.raises(llm.ModelConfigError):
        llm.AnthropicModel("", api_key="k")                              # 没模型名：没有默认模型
    with pytest.raises(llm.ModelConfigError):
        llm.OpenAICompatModel("m", base_url="", api_key="k")
    monkeypatch.setenv("RWC_LLM_API_KEY", "from-env")
    assert llm.build_model("anthropic:model-x", transport=_Fake(body={})).provider == "anthropic"
    m = llm.build_model("openai:cn-model@https://h.example/v1", transport=_Fake(body={}))
    assert m.provider == "openai-compatible" and m.base_url == "https://h.example/v1"
    with pytest.raises(llm.ModelConfigError):
        llm.build_model("whatever")


def test_errors_do_not_leak_the_key_and_fall_back_to_the_template(tmp_path):
    bad = _Fake(status=401, body={"error": {"message": "invalid key k-secret"}})
    m = llm.OpenAICompatModel("m", base_url="https://h/v1", api_key="k-secret", transport=bad)
    with pytest.raises(llm.ModelError) as exc:
        m.complete("s", "u")
    assert "k-secret" not in str(exc.value) and "k-secret" not in repr(m)
    with pytest.raises(llm.ModelError):
        llm.AnthropicModel("m", api_key="k", transport=_Fake(body={"oops": 1})).complete("s", "u")
    speaker = RecordingSpeaker()
    director = Director(m, speaker)
    ins = director.instruct(TaskSpec("t", "wipe", "擦桌子"))
    assert ins.fallback and ins.text == "请演示：擦桌子。"


def test_agent_info_records_provider_and_host_but_never_the_key(tmp_path):
    fake = _Fake(body={"choices": [{"message": {"content": "请演示擦桌子"}}]})
    m = llm.OpenAICompatModel("cn-model", base_url="https://api.example.cn/v1", api_key="k-secret", transport=fake)
    ins = Director(m, RecordingSpeaker()).instruct(TaskSpec("t", "wipe", "擦桌子"))
    info = ins.agent_info()
    assert info["model_id"] == "cn-model" and info["provider"] == {"provider": "openai-compatible",
                                                                    "host": "api.example.cn"}
    assert "k-secret" not in json.dumps(info) and not ins.fallback
