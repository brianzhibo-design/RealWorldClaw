"""LeRobot 加载验证脚本与 T9 屏幕同步脚本（不装 LeRobot、不联网、不需要硬件）。"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

from api.collection.export_lerobot_arm import export_lerobot_arm
from rig import sim
from rig.config import so101_config
from rig.recorder import EpisodeMeta
from rig.session import AttemptPlan, SimOperator, build_sim_rig

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"


def _load(name):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def dataset(tmp_path_factory):
    pytest.importorskip("pyarrow")
    tmp = tmp_path_factory.mktemp("ds")
    rig = build_sim_rig(so101_config())
    op = SimOperator(rig, [AttemptPlan()])
    path = rig.teleop.teleop(tmp / "e", EpisodeMeta("e", "t", "擦", {"model_id": "m"}, "o"), op.prepare(None, 1))
    export_lerobot_arm(out_dir=tmp / "d", episodes=[{"storage_dir": path}], allow_screen_method=True)
    return tmp / "d"


def test_file_checks_pass_on_a_real_export(dataset):
    v = _load("verify_lerobot_load")
    res = v.check_files(dataset)
    assert res["ok"], [c for c in res["checks"] if not c["passed"]]


def test_file_checks_catch_a_broken_dataset(dataset, tmp_path):
    import shutil

    bad = tmp_path / "bad"
    shutil.copytree(dataset, bad)
    info = json.loads((bad / "meta/info.json").read_text())
    info["features"]["action"]["shape"] = [5]
    info["total_frames"] += 1
    (bad / "meta/info.json").write_text(json.dumps(info))
    v = _load("verify_lerobot_load")
    failed = {c["check"] for c in v.check_files(bad)["checks"] if not c["passed"]}
    assert "动作维数 = 状态维数" in failed and "帧数 = total_frames" in failed


def test_without_lerobot_the_script_stops_with_code_3_and_asks_for_consent(dataset, capsys):
    v = _load("verify_lerobot_load")
    try:
        import lerobot  # noqa: F401

        pytest.skip("本机装了 LeRobot")
    except ImportError:
        pass
    assert v.main([str(dataset)]) == 3
    assert "自行安装 LeRobot" in capsys.readouterr().out


def test_lerobot_checks_with_a_stub_loader(dataset):
    v = _load("verify_lerobot_load")
    info = json.loads((dataset / "meta/info.json").read_text())

    class T:  # 只有 shape 的替身张量
        def __init__(self, *shape):
            self.shape = shape

    class Stub:
        def __init__(self, repo_id, root=None):
            self.n = info["total_frames"]

        def __len__(self):
            return self.n

        def __getitem__(self, i):
            return {
                k: T(*(v["shape"] if v["dtype"] != "video" else (3, v["shape"][0], v["shape"][1])))
                if v["shape"] != [1]
                else T()
                for k, v in info["features"].items()
            }

    assert v.check_with_lerobot(dataset, "x/y", dataset_cls=Stub)["ok"]

    class Broken(Stub):
        def __init__(self, *a, **k):
            raise ValueError("版本不对")

    res = v.check_with_lerobot(dataset, "x/y", dataset_cls=Broken)
    assert not res["ok"] and "版本不对" in res["checks"][0]["detail"]


def test_t9_script_in_simulation_writes_report_and_record(tmp_path, capsys):
    t9 = _load("t9_screen_sync")
    assert t9.main(["--sim", "--repeats", "3", "--out", str(tmp_path / "t9")]) == 0
    rep = json.loads((tmp_path / "t9/t9_sync_report.json").read_text())
    assert rep["summary"]["repeats"] == 3 and rep["summary"]["usable"] == 3 and len(rep["runs"]) == 3
    assert set(rep["summary"]["cameras"]) == {"wrist", "overview"}
    record = (tmp_path / "t9/t9_sync_record.md").read_text()
    assert "不是实测" in record and "不确定度" in record and "记录栏" in record


def test_t9_summary_verdicts_follow_the_qc_thresholds():
    t9 = _load("t9_screen_sync")

    def mk(off):
        return {
            "usable": True,
            "cameras": {"wrist": {"offset_ms": off}},
            "inter_camera_ms": None,
            "uncertainty_ms": {"x": 1},
        }

    assert t9.summarize([mk(2.0), mk(2.4)])["cameras"]["wrist"]["verdict"] == "pass"
    assert t9.summarize([mk(6.0)])["cameras"]["wrist"]["verdict"] == "warn"
    assert t9.summarize([mk(11.0), mk(12.0)])["cameras"]["wrist"]["verdict"] == "fail"
    assert t9.summarize([{"usable": False, "cameras": {}}])["usable"] == 0
    assert sim is not None
