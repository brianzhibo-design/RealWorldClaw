"""数据采集最小闭环的端到端测试：登记设备 → 建任务 → 领取 → 上传 → 质检 → 记账 → 导出。

本文件自带夹具（独立的临时数据库和落盘目录），整个模块共用一个库；
conftest 里给每个测试换新库的 `_fresh_db` 在本文件里用同名夹具覆盖掉了。
"""

from __future__ import annotations

import io
import json
import os
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

os.environ.setdefault("RWC_API_KEY", "test-key-for-ci")
os.environ.setdefault("JWT_SECRET_KEY", "test-jwt-secret")
os.environ["TESTING"] = "1"

API = "/api/v1"
COL = f"{API}/collection"
RATE = 60.0          # 每有效小时报酬
DURATION = 12.0      # 合成采集包时长（秒）


class Env:
    """一组互相关联的测试状态：客户端、三个账号、设备、任务、领取。"""

    def __init__(self, client: TestClient, root: Path):
        self.client = client
        self.root = root
        self.packages = root / "packages"
        self.admin = self._register("col_admin")
        self.alice = self._register("col_alice")
        self.bob = self._register("col_bob")
        from api.database import get_db
        with get_db() as db:
            db.execute("UPDATE users SET role = 'admin' WHERE username = 'col_admin'")
        self.seed = 100

    def _register(self, username: str) -> dict:
        r = self.client.post(f"{API}/auth/register", json={
            "email": f"{username}@example.com", "username": username, "password": "CollectPass123!"})
        assert r.status_code == 201, r.text
        return {"Authorization": f"Bearer {r.json()['access_token']}"}

    def operator_id(self, headers: dict) -> str:
        return self.client.get(f"{COL}/me", headers=headers).json()["operator_id"]

    def make_device(self, headers: dict, serial: str) -> dict:
        r = self.client.post(f"{COL}/devices", headers=headers, json={
            "model": "claw-1", "serial": serial, "firmware_version": "0.1.0", "calibration_id": "cal-0001"})
        assert r.status_code == 201, r.text
        return r.json()

    def make_task(self, **overrides) -> dict:
        body = {"title": "厨房抓取", "instruction": "把杯子从台面放到架子上", "scene_type": "kitchen",
                "target_hours": 10, "rate_per_valid_hour": RATE, "device_models": ["claw-1"]}
        body.update(overrides)
        r = self.client.post(f"{COL}/tasks", headers=self.admin, json=body)
        assert r.status_code == 201, r.text
        return r.json()

    def claim(self, headers: dict, task_id: str, device_id: str) -> dict:
        r = self.client.post(f"{COL}/tasks/{task_id}/claim", headers=headers, json={"device_id": device_id})
        assert r.status_code == 201, r.text
        return r.json()

    def package(self, name: str, *, task_id: str, serial: str, operator_id: str, **kwargs) -> Path:
        from api.collection import synth
        self.seed += 1
        defects = synth.Defects(**kwargs.pop("defects", {}))
        spec = synth.SynthSpec(episode_id=name, task_id=task_id, device_id=serial, operator_id=operator_id,
                               duration_s=kwargs.pop("duration_s", DURATION), seed=kwargs.pop("seed", self.seed),
                               defects=defects, **kwargs)
        return synth.generate_episode(self.packages / name, spec)

    def upload(self, headers: dict, assignment_id: str, package_dir: Path) -> dict:
        """走与 CLI 相同的上传流程。"""
        from api.collection.uploader import upload_package
        self.client.headers.update(headers)
        try:
            return upload_package(self.client, assignment_id, package_dir, prefix=COL)
        finally:
            self.client.headers.pop("Authorization", None)

    def ledger(self, headers: dict, **params) -> dict:
        r = self.client.get(f"{COL}/ledger", headers=headers, params=params)
        assert r.status_code == 200, r.text
        return r.json()


@pytest.fixture(autouse=True)
def _fresh_db():
    """覆盖 conftest 里同名的夹具。

    conftest 的 `_fresh_db` 给每个测试换一个新的空库；本文件的账号、设备和任务
    是整个模块共用的，所以这里换成空操作，库由下面的 `env` 夹具统一管理。
    """
    yield


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    root = tmp_path_factory.mktemp("collection")
    import api.database as db_mod
    original_db = db_mod.DB_PATH
    original_dir = os.environ.get("RWC_COLLECTION_DIR")
    db_mod.DB_PATH = root / "test.db"
    os.environ["RWC_COLLECTION_DIR"] = str(root / "store")
    from api.main import app
    try:
        with TestClient(app) as client:
            yield Env(client, root)
    finally:
        db_mod.DB_PATH = original_db
        if original_dir is None:
            os.environ.pop("RWC_COLLECTION_DIR", None)
        else:
            os.environ["RWC_COLLECTION_DIR"] = original_dir


@pytest.fixture(scope="module")
def setup(env):
    """Alice 有一台设备并领取了任务；Bob 有另一台设备，没有领取。"""
    task = env.make_task()
    device = env.make_device(env.alice, "CLAW1-A001")
    bob_device = env.make_device(env.bob, "CLAW1-B001")
    assignment = env.claim(env.alice, task["id"], device["id"])
    return {"task": task, "device": device, "bob_device": bob_device, "assignment": assignment,
            "operator_id": assignment["operator_id"]}


def _pkg(env, setup, name, **kwargs):
    return env.package(name, task_id=setup["task"]["id"], serial="CLAW1-A001", operator_id=setup["operator_id"],
                       **kwargs)


# ─── 鉴权与权限 ──────────────────────────────────────────


def test_endpoints_require_login(env):
    assert env.client.get(f"{COL}/tasks").status_code in (401, 422)
    assert env.client.get(f"{COL}/tasks", headers={"Authorization": "Bearer nope"}).status_code == 401
    assert env.client.get(f"{COL}/ledger", headers={"Authorization": "Bearer nope"}).status_code == 401


def test_only_admin_can_create_tasks_review_and_export(env, setup):
    body = {"title": "t", "instruction": "i", "scene_type": "kitchen", "target_hours": 1, "rate_per_valid_hour": 1}
    assert env.client.post(f"{COL}/tasks", headers=env.alice, json=body).status_code == 403
    assert env.client.post(f"{COL}/tasks/{setup['task']['id']}/exports", headers=env.alice, json={}).status_code == 403
    assert env.client.post(f"{COL}/episodes/cep_x/review", headers=env.alice,
                           json={"decision": "pass", "note": "x"}).status_code == 403
    assert env.client.get(f"{COL}/exports", headers=env.alice).status_code == 403


# ─── 设备、任务、领取 ────────────────────────────────────


def test_device_registration_and_ownership(env, setup):
    duplicate = env.client.post(f"{COL}/devices", headers=env.bob, json={
        "model": "claw-1", "serial": "CLAW1-A001", "firmware_version": "0.1.0"})
    assert duplicate.status_code == 409

    mine = env.client.get(f"{COL}/devices", headers=env.alice).json()["devices"]
    assert [d["serial"] for d in mine] == ["CLAW1-A001"]
    assert mine[0]["owner_id"] and mine[0]["calibration_id"] == "cal-0001"

    # 别人改不了我的设备，也不能借“查看全部”看到
    other = env.client.patch(f"{COL}/devices/{setup['device']['id']}", headers=env.bob, json={"status": "retired"})
    assert other.status_code == 404
    bobs = env.client.get(f"{COL}/devices", headers=env.bob, params={"all_owners": True}).json()["devices"]
    assert [d["serial"] for d in bobs] == ["CLAW1-B001"]
    everyone = env.client.get(f"{COL}/devices", headers=env.admin, params={"all_owners": True}).json()["devices"]
    assert {d["serial"] for d in everyone} >= {"CLAW1-A001", "CLAW1-B001"}

    updated = env.client.patch(f"{COL}/devices/{setup['bob_device']['id']}", headers=env.bob,
                               json={"firmware_version": "0.2.0"})
    assert updated.status_code == 200 and updated.json()["firmware_version"] == "0.2.0"


def test_task_listing_and_claim_rules(env, setup):
    task = setup["task"]
    listed = env.client.get(f"{COL}/tasks", headers=env.bob).json()["tasks"]
    assert task["id"] in [t["id"] for t in listed]
    assert task["rate_per_valid_hour"] == RATE and task["rate_cents_per_valid_hour"] == 6000

    # 不能重复领取；不能拿别人的设备领取
    again = env.client.post(f"{COL}/tasks/{task['id']}/claim", headers=env.alice,
                            json={"device_id": setup["device"]["id"]})
    assert again.status_code == 409
    stolen = env.client.post(f"{COL}/tasks/{task['id']}/claim", headers=env.bob,
                             json={"device_id": setup["device"]["id"]})
    assert stolen.status_code == 404

    # 型号不符的设备领不了
    r = env.client.post(f"{COL}/devices", headers=env.bob, json={
        "model": "other-gripper", "serial": "OTHER-0001", "firmware_version": "1.0"})
    wrong_model = env.client.post(f"{COL}/tasks/{task['id']}/claim", headers=env.bob,
                                  json={"device_id": r.json()["id"]})
    assert wrong_model.status_code == 409

    # 暂停的任务对采集员不可见，也领不了
    paused = env.make_task(title="暂停的任务")
    env.client.patch(f"{COL}/tasks/{paused['id']}", headers=env.admin, json={"status": "paused"})
    assert env.client.get(f"{COL}/tasks/{paused['id']}", headers=env.bob).status_code == 404
    claim = env.client.post(f"{COL}/tasks/{paused['id']}/claim", headers=env.bob,
                            json={"device_id": setup["bob_device"]["id"]})
    assert claim.status_code == 409


# ─── 上传 → 质检 → 记账 ──────────────────────────────────


def test_clean_episode_passes_and_is_credited(env, setup):
    result = env.upload(env.alice, setup["assignment"]["id"], _pkg(env, setup, "ep-clean-1"))
    assert result["status"] == "passed"
    assert result["qc_summary"] == {"verdict": "passed", "failed_checks": [], "warned_checks": []}
    assert result["valid_duration_s"] == pytest.approx(DURATION, abs=0.05)

    detail = env.client.get(f"{COL}/episodes/{result['id']}", headers=env.alice).json()
    assert [e["to_status"] for e in detail["events"]] == ["uploading", "uploaded", "auto_qc_done", "passed"]
    assert "storage_dir" not in detail and "manifest_json" not in detail

    (entry,) = detail["ledger_entries"]
    assert entry["entry_type"] == "credit" and entry["reason"] == "auto_qc_passed"
    assert entry["valid_seconds"] == pytest.approx(result["valid_duration_s"])
    assert entry["amount_cents"] == round(result["valid_duration_s"] / 3600 * RATE * 100)
    # 台账条目能指回当时的质检报告和数据本身
    assert entry["qc_report_digest"] == detail["qc_report_digest"]
    assert entry["qc_rules_version"] == detail["qc_report"]["rules_version"]
    assert entry["package_fingerprint"] == detail["package_fingerprint"]

    me = env.client.get(f"{COL}/me", headers=env.alice).json()
    assert me["ledger"]["valid_seconds"] == pytest.approx(result["valid_duration_s"])


def test_upload_rejects_tampered_file_and_incomplete_package(env, setup):
    package = _pkg(env, setup, "ep-tampered", defects={"corrupt_after_manifest": "imu.csv"})
    manifest = json.loads((package / "manifest.json").read_text())
    created = env.client.post(f"{COL}/episodes", headers=env.alice,
                              json={"assignment_id": setup["assignment"]["id"], "manifest": manifest})
    assert created.status_code == 201
    pk = created.json()["id"]

    bad = env.client.put(f"{COL}/episodes/{pk}/files/imu.csv", headers=env.alice,
                         content=(package / "imu.csv").read_bytes())
    assert bad.status_code in (413, 422)
    unlisted = env.client.put(f"{COL}/episodes/{pk}/files/extra.bin", headers=env.alice, content=b"x")
    assert unlisted.status_code == 400
    traversal = env.client.put(f"{COL}/episodes/{pk}/files/..%2F..%2Fevil", headers=env.alice, content=b"x")
    assert traversal.status_code in (400, 404)

    ok = env.client.put(f"{COL}/episodes/{pk}/files/pose.csv", headers=env.alice,
                        content=(package / "pose.csv").read_bytes())
    assert ok.status_code == 200 and "pose.csv" not in ok.json()["missing_files"]

    incomplete = env.client.post(f"{COL}/episodes/{pk}/finalize", headers=env.alice)
    assert incomplete.status_code == 409
    assert "imu.csv" in incomplete.json()["detail"]["missing"]

    # 没定稿的包不产生台账，可以放弃
    assert env.client.delete(f"{COL}/episodes/{pk}", headers=env.alice).status_code == 204
    assert env.client.get(f"{COL}/episodes/{pk}", headers=env.alice).status_code == 404
    assert not list((env.root / "store" / "episodes" / pk).glob("*"))


def test_manifest_must_match_assignment(env, setup):
    package = _pkg(env, setup, "ep-wrong-task")
    manifest = json.loads((package / "manifest.json").read_text())
    manifest["task_id"] = "ctask_someone_elses"
    r = env.client.post(f"{COL}/episodes", headers=env.alice,
                        json={"assignment_id": setup["assignment"]["id"], "manifest": manifest})
    assert r.status_code == 422
    manifest["schema_version"] = "rwc-episode/9.9"
    r = env.client.post(f"{COL}/episodes", headers=env.alice,
                        json={"assignment_id": setup["assignment"]["id"], "manifest": manifest})
    assert r.status_code == 422


@pytest.mark.parametrize("name, defects, failed_check", [
    ("ep-dropped-frames", {"drop_video_frames": 0.05}, "rates"),
    ("ep-shuffled", {"shuffle_timestamps": "imu"}, "timestamps_monotonic"),
    ("ep-sync-offset", {"sync_offset_ms": 25.0}, "clock_alignment"),
    ("ep-sync-tampered", {"tamper_board_timestamps_ms": 4.0}, "sync"),
])
def test_defective_episode_is_rejected_and_not_credited(env, setup, name, defects, failed_check):
    before = env.ledger(env.alice)["summary"]["valid_seconds"]
    result = env.upload(env.alice, setup["assignment"]["id"], _pkg(env, setup, name, defects=defects))
    assert result["status"] == "rejected"
    assert failed_check in result["qc_summary"]["failed_checks"]
    assert result["valid_duration_s"] == 0
    detail = env.client.get(f"{COL}/episodes/{result['id']}", headers=env.alice).json()
    assert detail["ledger_entries"] == []
    assert detail["events"][-1]["to_status"] == "rejected"
    assert env.ledger(env.alice)["summary"]["valid_seconds"] == before


def test_episode_from_unregistered_identity_is_rejected(env, setup):
    """manifest 里的设备序列号或采集员假名对不上登记信息 → 拒收。"""
    wrong_device = env.package("ep-wrong-device", task_id=setup["task"]["id"], serial="CLAW1-ZZZZ",
                               operator_id=setup["operator_id"])
    result = env.upload(env.alice, setup["assignment"]["id"], wrong_device)
    assert result["status"] == "rejected" and "consistency" in result["qc_summary"]["failed_checks"]


def test_duplicates_are_caught(env, setup):
    original_dir = _pkg(env, setup, "ep-original", seed=4242)
    original = env.upload(env.alice, setup["assignment"]["id"], original_dir)
    assert original["status"] == "passed"

    # 1) 同一个 episode_id 再交一次：登记阶段就拒绝
    manifest = json.loads((original_dir / "manifest.json").read_text())
    again = env.client.post(f"{COL}/episodes", headers=env.alice,
                            json={"assignment_id": setup["assignment"]["id"], "manifest": manifest})
    assert again.status_code == 409

    # 2) 文件原样、只换 episode_id：整包指纹和文件哈希都命中
    from api.collection import synth
    repackaged = env.upload(env.alice, setup["assignment"]["id"],
                            synth.repackage(original_dir, env.packages / "ep-repackaged", "ep-repackaged"))
    assert repackaged["status"] == "rejected"
    assert repackaged["qc_summary"]["failed_checks"] == ["duplicate"]
    hits = next(c for c in repackaged["qc_report"]["checks"] if c["id"] == "duplicate")["measured"]["hits"]
    assert {h["kind"] for h in hits} >= {"package", "file"}
    assert {h["episode_id"] for h in hits} == {"ep-original"}

    # 3) 同一段动作、时间戳整体平移、视频重新封装：文件哈希全变，轨迹指纹仍命中
    restamped = env.upload(env.alice, setup["assignment"]["id"], _pkg(
        env, setup, "ep-restamped", seed=4242, t0_ns=7_000_000_000_321, video_seed=777))
    assert restamped["status"] == "rejected"
    hits = next(c for c in restamped["qc_report"]["checks"] if c["id"] == "duplicate")["measured"]["hits"]
    assert [h["kind"] for h in hits] == ["trajectory"]

    # 重复包不计入有效时长
    episodes = env.client.get(f"{COL}/episodes", headers=env.alice, params={"status": "rejected"}).json()["episodes"]
    assert all(e["valid_duration_s"] == 0 for e in episodes)


def test_manual_review_and_revocation(env, setup):
    result = env.upload(env.alice, setup["assignment"]["id"],
                        _pkg(env, setup, "ep-borderline", defects={"sync_offset_ms": 12.5}))
    assert result["status"] == "needs_review" and result["qc_summary"]["warned_checks"] == ["clock_alignment"]
    pk = result["id"]
    before = env.ledger(env.alice)["summary"]["valid_seconds"]

    # 待复核期间不记账；采集员自己不能复核
    assert env.client.get(f"{COL}/episodes/{pk}", headers=env.alice).json()["ledger_entries"] == []
    assert env.client.post(f"{COL}/episodes/{pk}/review", headers=env.alice,
                           json={"decision": "pass", "note": "please"}).status_code == 403

    passed = env.client.post(f"{COL}/episodes/{pk}/review", headers=env.admin,
                             json={"decision": "pass", "note": "同步误差在可接受范围，放行"})
    assert passed.status_code == 200 and passed.json()["status"] == "passed"
    assert passed.json()["valid_duration_s"] == pytest.approx(DURATION, abs=0.1)
    after_pass = env.ledger(env.alice)["summary"]["valid_seconds"]
    assert after_pass == pytest.approx(before + passed.json()["valid_duration_s"])

    # 已通过的包不能再“通过”一次（否则会重复记账）
    twice = env.client.post(f"{COL}/episodes/{pk}/review", headers=env.admin, json={"decision": "pass", "note": "x"})
    assert twice.status_code == 409

    # 撤销：追加一条冲销，原来的入账条目保留
    revoked = env.client.post(f"{COL}/episodes/{pk}/review", headers=env.admin,
                              json={"decision": "reject", "note": "买家反馈画面遮挡"})
    assert revoked.status_code == 200 and revoked.json()["status"] == "rejected"
    detail = env.client.get(f"{COL}/episodes/{pk}", headers=env.admin).json()
    assert [e["entry_type"] for e in detail["ledger_entries"]] == ["credit", "reversal"]
    assert [e["reason"] for e in detail["ledger_entries"]] == ["manual_review_passed", "manual_revocation"]
    assert sum(e["valid_seconds"] for e in detail["ledger_entries"]) == pytest.approx(0)
    assert sum(e["amount_cents"] for e in detail["ledger_entries"]) == 0
    assert detail["ledger_entries"][1]["created_by"] == detail["reviewed_by"]
    assert [e["to_status"] for e in detail["events"]][-3:] == ["needs_review", "passed", "rejected"]
    assert env.ledger(env.alice)["summary"]["valid_seconds"] == pytest.approx(before)

    # 拒收是终态
    reopen = env.client.post(f"{COL}/episodes/{pk}/review", headers=env.admin, json={"decision": "pass", "note": "x"})
    assert reopen.status_code == 409


def test_collectors_cannot_see_or_use_each_others_data(env, setup):
    mine = env.client.get(f"{COL}/episodes", headers=env.alice).json()
    assert mine["total"] >= 1
    pk = mine["episodes"][0]["id"]

    assert env.client.get(f"{COL}/episodes/{pk}", headers=env.bob).status_code == 404
    assert env.client.get(f"{COL}/episodes", headers=env.bob, params={"all_uploaders": True}).json()["total"] == 0
    assert env.client.post(f"{COL}/episodes/{pk}/finalize", headers=env.bob).status_code == 404
    assert env.client.delete(f"{COL}/episodes/{pk}", headers=env.bob).status_code == 404

    # Bob 查台账时即使指定 Alice 的账号，也只能看到自己的
    alice_id = env.client.get(f"{API}/auth/me", headers=env.alice).json()["id"]
    bobs = env.ledger(env.bob, collector_id=alice_id)
    assert bobs["entries"] == [] and bobs["summary"]["valid_seconds"] == 0
    assert len(env.ledger(env.admin, collector_id=alice_id)["entries"]) >= 1

    # Bob 不能用 Alice 的领取记录上传
    package = env.package("ep-bob-borrowed", task_id=setup["task"]["id"], serial="CLAW1-B001",
                          operator_id=env.operator_id(env.bob))
    manifest = json.loads((package / "manifest.json").read_text())
    r = env.client.post(f"{COL}/episodes", headers=env.bob,
                        json={"assignment_id": setup["assignment"]["id"], "manifest": manifest})
    assert r.status_code == 404

    # 假名互不相同，且不暴露账号信息
    assert env.operator_id(env.alice) != env.operator_id(env.bob)
    assert "col_alice" not in env.operator_id(env.alice)


# ─── 导出 ────────────────────────────────────────────────


def test_export_lerobot_v3_and_quality_report(env, setup):
    import pyarrow.parquet as pq

    task_id = setup["task"]["id"]
    second = env.upload(env.alice, setup["assignment"]["id"], _pkg(env, setup, "ep-clean-2"))
    assert second["status"] == "passed"
    passed = env.client.get(f"{COL}/episodes", headers=env.admin,
                            params={"task_id": task_id, "status": "passed", "all_uploaders": True}).json()
    n = passed["total"]
    assert n >= 3

    r = env.client.post(f"{COL}/tasks/{task_id}/exports", headers=env.admin, json={"buyer_ref": "buyer-a"})
    assert r.status_code == 201, r.text
    export = r.json()
    assert export["episode_count"] == n
    root = env.root / "store" / "exports" / export["id"]
    dataset = root / "lerobot_v3"

    # 目录结构
    for relative in ("meta/info.json", "meta/stats.json", "meta/tasks.parquet",
                     "meta/episodes/chunk-000/file-000.parquet", "data/chunk-000/file-000.parquet",
                     "videos/observation.images.wrist/chunk-000/file-000.mp4",
                     "meta/rwc/episodes_provenance.jsonl", "meta/rwc/calibration/c0ffee000001.json"):
        assert (dataset / relative).is_file(), relative
    assert len(list((dataset / "videos/observation.images.wrist/chunk-000").glob("*.mp4"))) == n

    # info.json
    info = json.loads((dataset / "meta/info.json").read_text())
    assert info["codebase_version"] == "v3.0"
    assert info["fps"] == 60 and info["total_episodes"] == n and info["total_tasks"] == 1
    assert info["splits"] == {"train": f"0:{n}"}
    assert info["data_path"] == "data/chunk-{chunk_index:03d}/file-{file_index:03d}.parquet"
    assert info["video_path"] == "videos/{video_key}/chunk-{chunk_index:03d}/file-{file_index:03d}.mp4"
    features = info["features"]
    assert features["observation.state"] == {
        "dtype": "float32", "shape": [10],
        "names": ["x", "y", "z", "r11", "r21", "r31", "r12", "r22", "r32", "gripper_width_m"]}
    assert features["action"]["shape"] == [10] and features["observation.imu"]["shape"] == [6]
    assert features["observation.force"]["shape"] == [2] and info["robot_type"] == "claw-1"
    assert features["observation.images.wrist"]["dtype"] == "video"
    assert features["observation.images.wrist"]["shape"] == [1440, 1920, 3]
    for name, dtype in (("observation.t_ns", "int64"), ("timestamp", "float32"), ("frame_index", "int64"),
                        ("episode_index", "int64"),
                        ("index", "int64"), ("task_index", "int64")):
        assert features[name] == {"dtype": dtype, "shape": [1], "names": None}

    # 数据表：一帧一行，索引连续，时间戳 = 帧号 / fps
    data = pq.read_table(dataset / "data/chunk-000/file-000.parquet")
    assert data.num_rows == info["total_frames"] == export["total_frames"]
    assert set(data.column_names) == set(features) - {"observation.images.wrist"}
    columns = data.to_pydict()
    assert columns["index"] == list(range(data.num_rows))
    assert sorted(set(columns["episode_index"])) == list(range(n))
    assert set(columns["task_index"]) == {0}
    assert columns["timestamp"][1] == pytest.approx(1 / 60, abs=1e-6)
    assert len(columns["observation.state"][0]) == 10
    # 姿态是旋转矩阵的前两列：各自单位长、互相垂直；开度单位是米
    state = columns["observation.state"][5]
    c1, c2 = state[3:6], state[6:9]
    assert sum(v * v for v in c1) == pytest.approx(1.0, abs=1e-4)
    assert sum(v * v for v in c2) == pytest.approx(1.0, abs=1e-4)
    assert sum(a * b for a, b in zip(c1, c2)) == pytest.approx(0.0, abs=1e-4)
    assert 0.0 <= state[9] < 0.2
    # 动作 = 下一帧的状态；帧的真实时间戳单调
    assert columns["action"][0] == pytest.approx(columns["observation.state"][1], abs=1e-6)
    assert columns["observation.t_ns"][1] > columns["observation.t_ns"][0]
    # 原始频率的数据在 raw/ 里（视频除外，它已经在数据集里）
    assert (root / "raw" / "ep-clean-1" / "manifest.json").is_file()
    assert (root / "raw" / "ep-clean-1" / "imu.csv").is_file()
    assert not (root / "raw" / "ep-clean-1" / "wrist.mp4").exists()
    assert pq.ParquetFile(dataset / "data/chunk-000/file-000.parquet").num_row_groups == n

    # episodes 表
    episodes = pq.read_table(dataset / "meta/episodes/chunk-000/file-000.parquet").to_pylist()
    assert [e["episode_index"] for e in episodes] == list(range(n))
    assert sum(e["length"] for e in episodes) == data.num_rows
    assert episodes[0]["dataset_from_index"] == 0
    for previous, current in zip(episodes, episodes[1:]):
        assert current["dataset_from_index"] == previous["dataset_to_index"]
    first = episodes[0]
    assert first["tasks"] == [setup["task"]["instruction"]]
    assert first["videos/observation.images.wrist/from_timestamp"] == 0.0
    assert first["videos/observation.images.wrist/to_timestamp"] == pytest.approx(first["length"] / 60)
    assert len(first["stats/observation.state/mean"]) == 10 and first["stats/action/count"] == [first["length"]]

    tasks = pq.read_table(dataset / "meta/tasks.parquet").to_pylist()
    assert tasks == [{"task_index": 0, "task": setup["task"]["instruction"]}]
    stats = json.loads((dataset / "meta/stats.json").read_text())
    assert set(stats["observation.state"]) == {"min", "max", "mean", "std", "count", "q01", "q10", "q50", "q90", "q99"}
    assert stats["observation.state"]["count"] == [data.num_rows]

    # 溯源信息里只有假名，没有账号
    provenance_text = (dataset / "meta/rwc/episodes_provenance.jsonl").read_text()
    provenance = [json.loads(line) for line in provenance_text.splitlines()]
    assert len(provenance) == n
    assert {p["operator_id"] for p in provenance} == {setup["operator_id"]}
    exported_text = provenance_text + (root / "quality_report.json").read_text()
    assert "col_alice" not in exported_text and "@example.com" not in exported_text

    # 质量报告
    report = env.client.get(f"{COL}/exports/{export['id']}/quality-report", headers=env.admin).json()
    assert report == json.loads((root / "quality_report.json").read_text())
    assert report["dataset"]["episodes"] == n and report["dataset"]["frames"] == data.num_rows
    assert report["funnel"]["by_status"]["passed"] == n
    assert report["funnel"]["by_status"]["rejected"] >= 7
    assert report["funnel"]["rejected_as_duplicate"] == 2
    for check in ("rates", "timestamps_monotonic", "sync", "clock_alignment", "duplicate"):
        assert report["funnel"]["reject_reasons"][check] >= 1
    assert report["metrics"]["clock_alignment_error_ms"]["max"] <= 10
    assert report["metrics"]["sync_method_disagreement_ms"]["max"] <= 5
    assert report["metrics"]["device_reported"]["force_zero_drift_n"]["n"] == n
    rejected = {r["episode_id"]: r for r in report["rejected_episodes"]}
    assert "ep-dropped-frames" in rejected and rejected["ep-dropped-frames"]["reasons"]
    assert report["metrics"]["rate_hz"]["imu"]["min"] >= 100
    assert report["qc"]["thresholds"]["sync_max_error_ms"] == 10.0
    assert len(report["episodes"]) == n
    markdown = (root / "quality_report.md").read_text()
    assert "数据批次质量报告" in markdown and "ep-clean-1" in markdown and "不合格采集包与原因" in markdown

    # 打包下载
    download = env.client.get(f"{COL}/exports/{export['id']}/download", headers=env.admin)
    assert download.status_code == 200
    names = zipfile.ZipFile(io.BytesIO(download.content)).namelist()
    assert "quality_report.md" in names and "lerobot_v3/meta/info.json" in names
    assert "raw/ep-clean-1/pose.csv" in names

    # 同一批数据不会重复交付给同一个对象；交付给另一个对象可以
    repeat = env.client.post(f"{COL}/tasks/{task_id}/exports", headers=env.admin, json={"buyer_ref": "buyer-a"})
    assert repeat.status_code == 409
    other_buyer = env.client.post(f"{COL}/tasks/{task_id}/exports", headers=env.admin, json={"buyer_ref": "buyer-b"})
    assert other_buyer.status_code == 201 and other_buyer.json()["episode_count"] == n

    # 之后新通过的采集包，给老对象只增量导出这一个
    third = env.upload(env.alice, setup["assignment"]["id"], _pkg(env, setup, "ep-clean-3"))
    assert third["status"] == "passed"
    incremental = env.client.post(f"{COL}/tasks/{task_id}/exports", headers=env.admin, json={"buyer_ref": "buyer-a"})
    assert incremental.status_code == 201 and incremental.json()["episode_count"] == 1
    report = env.client.get(f"{COL}/exports/{incremental.json()['id']}/quality-report", headers=env.admin).json()
    assert report["funnel"]["passed_but_already_delivered_to_this_buyer"] == n
    assert [e["episode_id"] for e in report["episodes"]] == ["ep-clean-3"]

    listed = env.client.get(f"{COL}/exports", headers=env.admin, params={"task_id": task_id}).json()["exports"]
    assert len(listed) == 3


def test_task_progress_reflects_ledger(env, setup):
    task = env.client.get(f"{COL}/tasks/{setup['task']['id']}", headers=env.admin).json()
    summary = env.ledger(env.admin, task_id=setup["task"]["id"])["summary"]
    assert task["progress"]["valid_hours"] == pytest.approx(summary["valid_hours"], abs=1e-4)
    assert task["progress"]["episodes_by_status"]["passed"] >= 4
    assert summary["amount_cents_by_currency"]["CNY"] == sum(t["amount_cents"] for t in summary["by_task"])


def test_claim_is_closed_once_target_hours_are_reached(env, setup):
    tiny = env.make_task(title="很小的任务", target_hours=0.003)   # 10.8 秒
    assignment = env.claim(env.alice, tiny["id"], setup["device"]["id"])
    package = env.package("ep-tiny-task", task_id=tiny["id"], serial="CLAW1-A001", operator_id=setup["operator_id"])
    assert env.upload(env.alice, assignment["id"], package)["status"] == "passed"
    late = env.client.post(f"{COL}/tasks/{tiny['id']}/claim", headers=env.bob,
                           json={"device_id": setup["bob_device"]["id"]})
    assert late.status_code == 409
