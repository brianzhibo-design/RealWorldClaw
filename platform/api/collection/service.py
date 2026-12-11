"""数据采集业务流程：设备、任务、领取、采集包状态机、查重、有效时长台账。

采集包状态机：

    uploading ──收齐文件──▶ uploaded ──自动质检──▶ auto_qc_done ──┬─▶ passed
                                                                 ├─▶ rejected
                                                                 └─▶ needs_review ──人工──▶ passed / rejected
    passed ──人工撤销──▶ rejected   （台账追加一条冲销）

每次状态变化都写一条 collection_episode_events。台账只追加。
"""

from __future__ import annotations

import json
import secrets
import shutil
from decimal import ROUND_HALF_UP, Decimal
from typing import Optional

from fastapi import HTTPException

from . import episode_format as fmt
from . import qc as qc_rules
from .store import episode_dir, new_id, now_iso

STATUS_UPLOADING = "uploading"
STATUS_UPLOADED = "uploaded"
STATUS_AUTO_QC_DONE = "auto_qc_done"
STATUS_PASSED = "passed"
STATUS_REJECTED = "rejected"
STATUS_NEEDS_REVIEW = "needs_review"

ALLOWED_TRANSITIONS = {
    STATUS_UPLOADING: {STATUS_UPLOADED},
    STATUS_UPLOADED: {STATUS_AUTO_QC_DONE},
    STATUS_AUTO_QC_DONE: {STATUS_PASSED, STATUS_REJECTED, STATUS_NEEDS_REVIEW},
    STATUS_NEEDS_REVIEW: {STATUS_PASSED, STATUS_REJECTED},
    STATUS_PASSED: {STATUS_REJECTED},
    STATUS_REJECTED: set(),
}

# 参与“单个文件重复”比对的文件。标定文件在同一台设备的多个采集包之间本来就相同，不算重复。
_DEDUP_FILES = (fmt.VIDEO_FILENAME, "pose.csv", "imu.csv", "gripper.csv", "force.csv")


def _loads(text: Optional[str], default):
    if not text:
        return default
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return default


def is_admin(user: dict) -> bool:
    return user.get("role") == "admin"


# ─── 采集员假名 ──────────────────────────────────────────


def get_operator_id(db, user_id: str) -> str:
    """返回用户的采集员假名；第一次用到时生成。数据集里只出现假名，不出现账号信息。"""
    row = db.execute("SELECT operator_id FROM collection_operators WHERE user_id = ?", (user_id,)).fetchone()
    if row:
        return row["operator_id"]
    operator_id = f"op_{secrets.token_hex(6)}"
    db.execute("INSERT INTO collection_operators (user_id, operator_id, created_at) VALUES (?, ?, ?)",
               (user_id, operator_id, now_iso()))
    return operator_id


# ─── 行转换 ──────────────────────────────────────────────


def device_to_dict(row) -> dict:
    return dict(row)


def task_to_dict(row, progress: Optional[dict] = None) -> dict:
    d = dict(row)
    d["device_models"] = _loads(d.get("device_models"), [])
    d["requirements"] = _loads(d.get("requirements"), {})
    d["rate_per_valid_hour"] = d["rate_cents_per_valid_hour"] / 100
    if progress is not None:
        d["progress"] = progress
    return d


def episode_to_dict(row, *, include_report: bool = False) -> dict:
    d = dict(row)
    report = _loads(d.pop("qc_report_json", None), None)
    d.pop("manifest_json", None)
    d.pop("storage_dir", None)
    d["qc_summary"] = None if report is None else {
        "verdict": report.get("verdict"),
        "failed_checks": report.get("failed_checks", []),
        "warned_checks": report.get("warned_checks", []),
    }
    if include_report:
        d["qc_report"] = report
    return d


def task_progress(db, task_id: str) -> dict:
    valid = db.execute("SELECT COALESCE(SUM(valid_seconds), 0) AS s FROM collection_ledger WHERE task_id = ?",
                       (task_id,)).fetchone()["s"]
    counts = {r["status"]: r["c"] for r in db.execute(
        "SELECT status, COUNT(*) AS c FROM collection_episodes WHERE task_id = ? GROUP BY status", (task_id,))}
    return {"valid_hours": round(valid / 3600, 4), "episodes_by_status": counts}


# ─── 领取 ────────────────────────────────────────────────


def claim_task(db, user: dict, task_id: str, device_pk: str) -> dict:
    task = db.execute("SELECT * FROM collection_tasks WHERE id = ?", (task_id,)).fetchone()
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    if task["status"] != "open":
        raise HTTPException(status_code=409, detail="Task is not open for claiming")
    device = db.execute("SELECT * FROM collection_devices WHERE id = ?", (device_pk,)).fetchone()
    if not device or device["owner_id"] != user["id"]:
        raise HTTPException(status_code=404, detail="Device not found")
    if device["status"] != "active":
        raise HTTPException(status_code=409, detail="Device is not active")
    allowed = _loads(task["device_models"], [])
    if allowed and device["model"] not in allowed:
        raise HTTPException(status_code=409, detail="Device model is not accepted by this task")
    progress = task_progress(db, task_id)
    if progress["valid_hours"] >= task["target_hours"]:
        raise HTTPException(status_code=409, detail="Task has already reached its target hours")
    existing = db.execute(
        "SELECT id FROM collection_assignments WHERE task_id = ? AND user_id = ? AND status = 'active'",
        (task_id, user["id"])).fetchone()
    if existing:
        raise HTTPException(status_code=409, detail="You already have an active assignment for this task")
    assignment_id = new_id("casg")
    db.execute(
        "INSERT INTO collection_assignments (id, task_id, user_id, device_id, status, claimed_at) "
        "VALUES (?, ?, ?, ?, 'active', ?)", (assignment_id, task_id, user["id"], device_pk, now_iso()))
    row = db.execute("SELECT * FROM collection_assignments WHERE id = ?", (assignment_id,)).fetchone()
    result = dict(row)
    result["operator_id"] = get_operator_id(db, user["id"])
    result["device_serial"] = device["serial"]
    return result


# ─── 采集包：创建、收文件、定稿 ───────────────────────────


def _transition(db, episode: dict, to_status: str, *, actor_id: Optional[str] = None, note: str = "") -> None:
    from_status = episode["status"]
    if to_status not in ALLOWED_TRANSITIONS.get(from_status, set()):
        raise HTTPException(status_code=409, detail=f"Cannot move episode from {from_status} to {to_status}")
    now = now_iso()
    db.execute("UPDATE collection_episodes SET status = ?, updated_at = ? WHERE id = ?",
               (to_status, now, episode["id"]))
    db.execute(
        "INSERT INTO collection_episode_events (id, episode_pk, from_status, to_status, actor_id, note, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)", (new_id("cev"), episode["id"], from_status, to_status, actor_id, note, now))
    episode["status"] = to_status


def create_episode(db, user: dict, assignment_id: str, manifest_raw: dict) -> dict:
    """登记一个待上传的采集包。只校验清单和归属，不落任何数据文件。"""
    try:
        manifest = fmt.parse_manifest(manifest_raw)
    except fmt.FormatError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if not manifest.episode_id or not manifest.files:
        raise HTTPException(status_code=422, detail="manifest must contain episode_id and files")

    assignment = db.execute("SELECT * FROM collection_assignments WHERE id = ?", (assignment_id,)).fetchone()
    if not assignment or assignment["user_id"] != user["id"]:
        raise HTTPException(status_code=404, detail="Assignment not found")
    if assignment["status"] != "active":
        raise HTTPException(status_code=409, detail="Assignment is not active")
    if manifest.task_id != assignment["task_id"]:
        raise HTTPException(status_code=422, detail="manifest.task_id does not match the assignment's task")
    task = db.execute("SELECT status FROM collection_tasks WHERE id = ?", (assignment["task_id"],)).fetchone()
    if not task or task["status"] == "closed":
        raise HTTPException(status_code=409, detail="Task is closed")

    existing = db.execute("SELECT * FROM collection_episodes WHERE episode_id = ?", (manifest.episode_id,)).fetchone()
    if existing:
        # 同一个人还没传完的包可以接着传；其余情况一律视为重复提交
        if existing["uploader_id"] == user["id"] and existing["status"] == STATUS_UPLOADING \
                and existing["package_fingerprint"] == fmt.package_fingerprint(manifest):
            return episode_upload_view(db, dict(existing))
        raise HTTPException(status_code=409, detail="An episode with this episode_id has already been submitted")

    pk = new_id("cep")
    now = now_iso()
    directory = episode_dir(pk)
    directory.mkdir(parents=True, exist_ok=False)
    (directory / fmt.MANIFEST_NAME).write_text(json.dumps(manifest.raw, ensure_ascii=False, indent=2), encoding="utf-8")
    db.execute(
        """INSERT INTO collection_episodes
           (id, episode_id, task_id, assignment_id, device_id, uploader_id, operator_id, status, schema_version,
            manifest_json, package_fingerprint, storage_dir, created_at, updated_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (pk, manifest.episode_id, assignment["task_id"], assignment_id, assignment["device_id"], user["id"],
         get_operator_id(db, user["id"]), STATUS_UPLOADING, manifest.schema_version,
         json.dumps(manifest.raw, ensure_ascii=False), fmt.package_fingerprint(manifest), str(directory), now, now))
    db.execute(
        "INSERT INTO collection_episode_events (id, episode_pk, from_status, to_status, actor_id, note, created_at) "
        "VALUES (?, ?, NULL, ?, ?, ?, ?)", (new_id("cev"), pk, STATUS_UPLOADING, user["id"], "manifest accepted", now))
    row = db.execute("SELECT * FROM collection_episodes WHERE id = ?", (pk,)).fetchone()
    return episode_upload_view(db, dict(row))


def episode_upload_view(db, episode: dict) -> dict:
    manifest = fmt.parse_manifest(_loads(episode["manifest_json"], {}))
    received = {r["filename"] for r in db.execute(
        "SELECT filename FROM collection_episode_files WHERE episode_pk = ?", (episode["id"],))}
    return {
        "id": episode["id"], "episode_id": episode["episode_id"], "status": episode["status"],
        "expected_files": [
            {"filename": name, "sha256": meta["sha256"], "size_bytes": meta["size_bytes"], "received": name in received}
            for name, meta in sorted(manifest.files.items())
        ],
        "missing_files": sorted(set(manifest.files) - received),
    }


def get_episode_for(db, user: dict, episode_pk: str) -> dict:
    row = db.execute("SELECT * FROM collection_episodes WHERE id = ?", (episode_pk,)).fetchone()
    if not row or (row["uploader_id"] != user["id"] and not is_admin(user)):
        raise HTTPException(status_code=404, detail="Episode not found")
    return dict(row)


def record_file(db, episode: dict, filename: str, sha256: str, size_bytes: int) -> None:
    db.execute(
        "INSERT OR REPLACE INTO collection_episode_files (episode_pk, filename, sha256, size_bytes, received_at) "
        "VALUES (?, ?, ?, ?, ?)", (episode["id"], filename, sha256, size_bytes, now_iso()))
    total = db.execute("SELECT COALESCE(SUM(size_bytes), 0) AS s FROM collection_episode_files WHERE episode_pk = ?",
                       (episode["id"],)).fetchone()["s"]
    db.execute("UPDATE collection_episodes SET size_bytes = ?, updated_at = ? WHERE id = ?",
               (total, now_iso(), episode["id"]))


def find_duplicates(db, episode: dict, manifest: fmt.Manifest, trajectory_fp: Optional[str]) -> list[dict]:
    """在所有已定稿、未被拒收的采集包里找重复：整包相同、单个数据文件相同、轨迹相同。"""
    hits: dict[tuple[str, str], dict] = {}
    live = "e.id != ? AND e.status NOT IN ('uploading', 'rejected')"

    for row in db.execute(
            f"SELECT e.id, e.episode_id FROM collection_episodes e WHERE {live} AND e.package_fingerprint = ?",
            (episode["id"], episode["package_fingerprint"])):
        hits[("package", row["id"])] = {"kind": "package", "episode": row["id"], "episode_id": row["episode_id"]}

    for filename in _DEDUP_FILES:
        meta = manifest.files.get(filename)
        if not meta:
            continue
        for row in db.execute(
                f"""SELECT e.id, e.episode_id, f.filename FROM collection_episode_files f
                    JOIN collection_episodes e ON e.id = f.episode_pk
                    WHERE {live} AND f.sha256 = ?""", (episode["id"], meta["sha256"])):
            hits.setdefault(("file", row["id"]), {
                "kind": "file", "episode": row["id"], "episode_id": row["episode_id"], "filename": filename})

    if trajectory_fp:
        for row in db.execute(
                f"SELECT e.id, e.episode_id FROM collection_episodes e WHERE {live} AND e.trajectory_fingerprint = ?",
                (episode["id"], trajectory_fp)):
            hits[("trajectory", row["id"])] = {"kind": "trajectory", "episode": row["id"],
                                                "episode_id": row["episode_id"]}
    return list(hits.values())


def _append_ledger(db, episode: dict, task: dict, *, entry_type: str, valid_seconds: float, reason: str,
                   actor_id: Optional[str]) -> dict:
    rate = int(task["rate_cents_per_valid_hour"])
    amount = int((Decimal(str(valid_seconds)) * Decimal(rate) / Decimal(3600)).quantize(Decimal(1), ROUND_HALF_UP))
    entry_id = new_id("cled")
    db.execute(
        """INSERT INTO collection_ledger
           (id, collector_id, task_id, episode_pk, entry_type, valid_seconds, rate_cents_per_valid_hour, amount_cents,
            currency, qc_report_digest, qc_rules_version, package_fingerprint, reason, created_by, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (entry_id, episode["uploader_id"], episode["task_id"], episode["id"], entry_type, valid_seconds, rate, amount,
         task["currency"], episode["qc_report_digest"], episode["qc_rules_version"], episode["package_fingerprint"],
         reason, actor_id, now_iso()))
    return {"id": entry_id, "valid_seconds": valid_seconds, "amount_cents": amount}


def _credit(db, episode: dict, *, reason: str, actor_id: Optional[str]) -> None:
    task = dict(db.execute("SELECT * FROM collection_tasks WHERE id = ?", (episode["task_id"],)).fetchone())
    seconds = float(episode["measured_duration_s"])
    db.execute("UPDATE collection_episodes SET valid_duration_s = ? WHERE id = ?", (seconds, episode["id"]))
    episode["valid_duration_s"] = seconds
    _append_ledger(db, episode, task, entry_type="credit", valid_seconds=seconds, reason=reason, actor_id=actor_id)


def _reverse(db, episode: dict, *, reason: str, actor_id: Optional[str]) -> None:
    balance = db.execute("SELECT COALESCE(SUM(valid_seconds), 0) AS s FROM collection_ledger WHERE episode_pk = ?",
                         (episode["id"],)).fetchone()["s"]
    if balance > 0:
        task = dict(db.execute("SELECT * FROM collection_tasks WHERE id = ?", (episode["task_id"],)).fetchone())
        _append_ledger(db, episode, task, entry_type="reversal", valid_seconds=-balance, reason=reason,
                       actor_id=actor_id)
    db.execute("UPDATE collection_episodes SET valid_duration_s = 0 WHERE id = ?", (episode["id"],))
    episode["valid_duration_s"] = 0


def finalize_episode(db, episode: dict) -> dict:
    """文件收齐后定稿：uploaded → 自动质检 → 通过 / 拒收 / 待人工复核；通过即记账。"""
    view = episode_upload_view(db, episode)
    if view["missing_files"]:
        raise HTTPException(status_code=409, detail={"message": "Files are missing", "missing": view["missing_files"]})
    _transition(db, episode, STATUS_UPLOADED, actor_id=episode["uploader_id"], note="all files received")

    loaded = fmt.load_episode(episode["storage_dir"])
    trajectory_fp = fmt.trajectory_fingerprint(loaded)
    task = dict(db.execute("SELECT * FROM collection_tasks WHERE id = ?", (episode["task_id"],)).fetchone())
    task["device_models"] = _loads(task["device_models"], [])
    requirements = _loads(task["requirements"], {})
    device = db.execute("SELECT * FROM collection_devices WHERE id = ?", (episode["device_id"],)).fetchone()
    context = qc_rules.QCContext(
        task=task, device=dict(device) if device else None, operator_id=episode["operator_id"],
        duplicate_hits=find_duplicates(db, episode, loaded.manifest, trajectory_fp),
    )
    report = qc_rules.run_qc(loaded, qc_rules.QCConfig.from_overrides(requirements.get("qc")), context)
    digest = qc_rules.report_digest(report)
    db.execute(
        """UPDATE collection_episodes SET trajectory_fingerprint = ?, qc_report_json = ?, qc_report_digest = ?,
           qc_rules_version = ?, measured_duration_s = ?, updated_at = ? WHERE id = ?""",
        (trajectory_fp, json.dumps(report, ensure_ascii=False), digest, report["rules_version"],
         report["measured_duration_s"], now_iso(), episode["id"]))
    episode.update(trajectory_fingerprint=trajectory_fp, qc_report_digest=digest,
                   qc_rules_version=report["rules_version"], measured_duration_s=report["measured_duration_s"])
    _transition(db, episode, STATUS_AUTO_QC_DONE, note=f"auto QC {report['rules_version']}: {report['verdict']}")

    verdict = report["verdict"]
    if verdict == qc_rules.VERDICT_PASSED:
        _transition(db, episode, STATUS_PASSED, note="auto QC passed")
        _credit(db, episode, reason="auto_qc_passed", actor_id=None)
    elif verdict == qc_rules.VERDICT_REJECTED:
        _transition(db, episode, STATUS_REJECTED, note="; ".join(report["failed_checks"]))
    else:
        _transition(db, episode, STATUS_NEEDS_REVIEW, note="; ".join(report["warned_checks"]))
    row = db.execute("SELECT * FROM collection_episodes WHERE id = ?", (episode["id"],)).fetchone()
    return episode_to_dict(row, include_report=True)


def review_episode(db, admin: dict, episode_pk: str, decision: str, note: str) -> dict:
    """人工复核：待复核 → 通过 / 拒收；已通过 → 拒收（撤销，台账冲销）。"""
    row = db.execute("SELECT * FROM collection_episodes WHERE id = ?", (episode_pk,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Episode not found")
    episode = dict(row)
    if decision == "pass":
        if episode["status"] != STATUS_NEEDS_REVIEW:
            raise HTTPException(status_code=409, detail="Only episodes awaiting review can be passed manually")
        _transition(db, episode, STATUS_PASSED, actor_id=admin["id"], note=note)
        _credit(db, episode, reason="manual_review_passed", actor_id=admin["id"])
    else:
        was_passed = episode["status"] == STATUS_PASSED
        _transition(db, episode, STATUS_REJECTED, actor_id=admin["id"], note=note)
        if was_passed:
            _reverse(db, episode, reason="manual_revocation", actor_id=admin["id"])
    db.execute("UPDATE collection_episodes SET reviewed_by = ?, review_note = ?, updated_at = ? WHERE id = ?",
               (admin["id"], note, now_iso(), episode_pk))
    row = db.execute("SELECT * FROM collection_episodes WHERE id = ?", (episode_pk,)).fetchone()
    return episode_to_dict(row, include_report=True)


def abandon_episode(db, episode: dict) -> None:
    """删除一个还没传完的采集包（连同已收到的文件）。定稿之后的包不允许删除。"""
    if episode["status"] != STATUS_UPLOADING:
        raise HTTPException(status_code=409, detail="Only episodes that are still uploading can be abandoned")
    db.execute("DELETE FROM collection_episode_files WHERE episode_pk = ?", (episode["id"],))
    db.execute("DELETE FROM collection_episode_events WHERE episode_pk = ?", (episode["id"],))
    db.execute("DELETE FROM collection_episodes WHERE id = ?", (episode["id"],))
    shutil.rmtree(episode["storage_dir"], ignore_errors=True)


def ledger_summary(db, *, collector_id: Optional[str] = None, task_id: Optional[str] = None) -> dict:
    where, params = [], []
    if collector_id:
        where.append("collector_id = ?")
        params.append(collector_id)
    if task_id:
        where.append("task_id = ?")
        params.append(task_id)
    clause = ("WHERE " + " AND ".join(where)) if where else ""
    rows = db.execute(
        f"""SELECT task_id, currency, COALESCE(SUM(valid_seconds), 0) AS seconds,
                   COALESCE(SUM(amount_cents), 0) AS cents, COUNT(*) AS entries
            FROM collection_ledger {clause} GROUP BY task_id, currency ORDER BY task_id""", params).fetchall()
    by_task = [{"task_id": r["task_id"], "currency": r["currency"], "valid_seconds": round(r["seconds"], 3),
                "valid_hours": round(r["seconds"] / 3600, 4), "amount_cents": r["cents"], "entries": r["entries"]}
               for r in rows]
    return {
        "valid_seconds": round(sum(t["valid_seconds"] for t in by_task), 3),
        "valid_hours": round(sum(t["valid_seconds"] for t in by_task) / 3600, 4),
        "amount_cents_by_currency": {
            c: sum(t["amount_cents"] for t in by_task if t["currency"] == c) for c in {t["currency"] for t in by_task}
        },
        "by_task": by_task,
    }
