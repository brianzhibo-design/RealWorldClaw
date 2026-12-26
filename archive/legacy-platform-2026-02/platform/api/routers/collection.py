"""数据采集接口 — 设备登记、任务、领取、采集包上传与质检、有效时长台账、数据集导出。

鉴权使用现有的 JWT（`get_current_user`）和角色（`require_role`）：
- 采集员 = 任意登录用户：登记自己的设备、领取任务、上传采集包、看自己的台账；
- 管理员（role=admin）：建任务、人工复核、导出数据集、看全部数据。
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
from pathlib import Path
from typing import Literal, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from ..audit import log_audit
from ..collection import episode_format as fmt
from ..collection import service
from ..collection.export_lerobot import ExportError, export_lerobot_v3
from ..collection.quality_report import build_quality_report, render_markdown
from ..collection.store import export_dir, new_id, now_iso
from ..database import get_db
from ..deps import get_current_user, require_role

router = APIRouter(prefix="/collection", tags=["collection"])

MAX_FILE_BYTES = int(os.environ.get("RWC_COLLECTION_MAX_FILE_MB", "4096")) * 1024 * 1024
_ID = r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$"


# ─── 请求模型 ────────────────────────────────────────────


class DeviceCreate(BaseModel):
    model: str = Field(..., pattern=_ID)
    serial: str = Field(..., pattern=_ID, description="设备序列号，即采集包 manifest 里的 device_id")
    firmware_version: str = Field(..., min_length=1, max_length=64)
    calibration_id: Optional[str] = Field(None, pattern=_ID)
    source_order_id: Optional[str] = Field(None, max_length=64, description="制造这台设备的打印订单")
    notes: Optional[str] = Field(None, max_length=500)


class DeviceUpdate(BaseModel):
    firmware_version: Optional[str] = Field(None, min_length=1, max_length=64)
    calibration_id: Optional[str] = Field(None, pattern=_ID)
    status: Optional[Literal["active", "retired"]] = None
    notes: Optional[str] = Field(None, max_length=500)


class TaskCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=120)
    instruction: str = Field(..., min_length=1, max_length=2000)
    scene_type: str = Field(..., pattern=_ID)
    target_hours: float = Field(..., gt=0, le=1_000_000)
    rate_per_valid_hour: float = Field(..., ge=0, le=100_000, description="每有效小时报酬")
    currency: str = Field("CNY", pattern=r"^[A-Z]{3}$")
    device_models: list[str] = Field(default_factory=list)
    requirements: dict = Field(default_factory=dict, description="数据要求；requirements.qc 可覆盖质检阈值")


class TaskUpdate(BaseModel):
    status: Optional[Literal["open", "paused", "closed"]] = None
    target_hours: Optional[float] = Field(None, gt=0, le=1_000_000)


class ClaimRequest(BaseModel):
    device_id: str


class EpisodeCreate(BaseModel):
    assignment_id: str
    manifest: dict


class ReviewRequest(BaseModel):
    decision: Literal["pass", "reject"]
    note: str = Field(..., min_length=1, max_length=1000)


class ExportCreate(BaseModel):
    format: Literal["lerobot_v3"] = "lerobot_v3"
    buyer_ref: str = Field("", max_length=64, description="交付对象的内部代号")
    include_delivered: bool = Field(False, description="是否纳入已经交付给同一对象的采集包")
    include_raw: bool = Field(True, description="是否附带原始频率的采集包文件（raw/ 目录）")


# ─── 采集员身份 ──────────────────────────────────────────


@router.get("/me")
def my_collector_profile(user: dict = Depends(get_current_user)):
    """采集员假名与累计有效时长。采集 App 把这个假名写进 manifest.operator_id。"""
    with get_db() as db:
        return {
            "operator_id": service.get_operator_id(db, user["id"]),
            "ledger": service.ledger_summary(db, collector_id=user["id"]),
        }


# ─── 设备 ────────────────────────────────────────────────


@router.post("/devices", status_code=201)
def register_device(body: DeviceCreate, user: dict = Depends(get_current_user)):
    now = now_iso()
    device_id = new_id("cdev")
    with get_db() as db:
        if db.execute("SELECT 1 FROM collection_devices WHERE serial = ?", (body.serial,)).fetchone():
            raise HTTPException(status_code=409, detail="A device with this serial is already registered")
        db.execute(
            """INSERT INTO collection_devices
               (id, owner_id, model, serial, firmware_version, calibration_id, status, source_order_id, notes,
                created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, 'active', ?, ?, ?, ?)""",
            (device_id, user["id"], body.model, body.serial, body.firmware_version, body.calibration_id,
             body.source_order_id, body.notes, now, now))
        row = db.execute("SELECT * FROM collection_devices WHERE id = ?", (device_id,)).fetchone()
    return service.device_to_dict(row)


@router.get("/devices")
def list_devices(all_owners: bool = Query(False, description="管理员查看全部设备"),
                 user: dict = Depends(get_current_user)):
    with get_db() as db:
        if all_owners and service.is_admin(user):
            rows = db.execute("SELECT * FROM collection_devices ORDER BY created_at DESC").fetchall()
        else:
            rows = db.execute("SELECT * FROM collection_devices WHERE owner_id = ? ORDER BY created_at DESC",
                              (user["id"],)).fetchall()
    return {"devices": [service.device_to_dict(r) for r in rows]}


@router.patch("/devices/{device_id}")
def update_device(device_id: str, body: DeviceUpdate, user: dict = Depends(get_current_user)):
    changes = body.model_dump(exclude_unset=True, exclude_none=True)
    with get_db() as db:
        row = db.execute("SELECT * FROM collection_devices WHERE id = ?", (device_id,)).fetchone()
        if not row or (row["owner_id"] != user["id"] and not service.is_admin(user)):
            raise HTTPException(status_code=404, detail="Device not found")
        if changes:
            sets = ", ".join(f"{k} = ?" for k in changes)
            db.execute(f"UPDATE collection_devices SET {sets}, updated_at = ? WHERE id = ?",
                       (*changes.values(), now_iso(), device_id))
        row = db.execute("SELECT * FROM collection_devices WHERE id = ?", (device_id,)).fetchone()
    return service.device_to_dict(row)


# ─── 任务与领取 ──────────────────────────────────────────


@router.post("/tasks", status_code=201)
def create_task(body: TaskCreate, admin: dict = Depends(require_role("admin"))):
    task_id = new_id("ctask")
    now = now_iso()
    with get_db() as db:
        db.execute(
            """INSERT INTO collection_tasks
               (id, title, instruction, scene_type, target_hours, rate_cents_per_valid_hour, currency, device_models,
                requirements, status, created_by, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'open', ?, ?, ?)""",
            (task_id, body.title, body.instruction, body.scene_type, body.target_hours,
             round(body.rate_per_valid_hour * 100), body.currency, json.dumps(body.device_models),
             json.dumps(body.requirements, ensure_ascii=False), admin["id"], now, now))
        row = db.execute("SELECT * FROM collection_tasks WHERE id = ?", (task_id,)).fetchone()
    log_audit("collection.task.create", user_id=admin["id"], resource=task_id)
    return service.task_to_dict(row)


@router.get("/tasks")
def list_tasks(status: Optional[str] = Query(None), user: dict = Depends(get_current_user)):
    """采集员只看到开放中的任务；管理员可以按状态筛选全部任务。"""
    with get_db() as db:
        if service.is_admin(user):
            if status:
                rows = db.execute("SELECT * FROM collection_tasks WHERE status = ? ORDER BY created_at DESC",
                                  (status,)).fetchall()
            else:
                rows = db.execute("SELECT * FROM collection_tasks ORDER BY created_at DESC").fetchall()
        else:
            rows = db.execute(
                "SELECT * FROM collection_tasks WHERE status = 'open' ORDER BY created_at DESC").fetchall()
        return {"tasks": [service.task_to_dict(r, service.task_progress(db, r["id"])) for r in rows]}


@router.get("/tasks/{task_id}")
def get_task(task_id: str, user: dict = Depends(get_current_user)):
    with get_db() as db:
        row = db.execute("SELECT * FROM collection_tasks WHERE id = ?", (task_id,)).fetchone()
        if not row or (row["status"] != "open" and not service.is_admin(user)):
            raise HTTPException(status_code=404, detail="Task not found")
        return service.task_to_dict(row, service.task_progress(db, task_id))


@router.patch("/tasks/{task_id}")
def update_task(task_id: str, body: TaskUpdate, admin: dict = Depends(require_role("admin"))):
    changes = body.model_dump(exclude_unset=True, exclude_none=True)
    with get_db() as db:
        if not db.execute("SELECT 1 FROM collection_tasks WHERE id = ?", (task_id,)).fetchone():
            raise HTTPException(status_code=404, detail="Task not found")
        if changes:
            sets = ", ".join(f"{k} = ?" for k in changes)
            db.execute(f"UPDATE collection_tasks SET {sets}, updated_at = ? WHERE id = ?",
                       (*changes.values(), now_iso(), task_id))
        row = db.execute("SELECT * FROM collection_tasks WHERE id = ?", (task_id,)).fetchone()
        result = service.task_to_dict(row, service.task_progress(db, task_id))
    log_audit("collection.task.update", user_id=admin["id"], resource=task_id, details=json.dumps(changes))
    return result


@router.post("/tasks/{task_id}/claim", status_code=201)
def claim_task(task_id: str, body: ClaimRequest, user: dict = Depends(get_current_user)):
    with get_db() as db:
        return service.claim_task(db, user, task_id, body.device_id)


@router.get("/assignments")
def list_assignments(user: dict = Depends(get_current_user)):
    with get_db() as db:
        rows = db.execute("SELECT * FROM collection_assignments WHERE user_id = ? ORDER BY claimed_at DESC",
                          (user["id"],)).fetchall()
    return {"assignments": [dict(r) for r in rows]}


@router.post("/assignments/{assignment_id}/release")
def release_assignment(assignment_id: str, user: dict = Depends(get_current_user)):
    with get_db() as db:
        row = db.execute("SELECT * FROM collection_assignments WHERE id = ?", (assignment_id,)).fetchone()
        if not row or row["user_id"] != user["id"]:
            raise HTTPException(status_code=404, detail="Assignment not found")
        if row["status"] == "active":
            db.execute("UPDATE collection_assignments SET status = 'released', released_at = ? WHERE id = ?",
                       (now_iso(), assignment_id))
        row = db.execute("SELECT * FROM collection_assignments WHERE id = ?", (assignment_id,)).fetchone()
    return dict(row)


# ─── 采集包 ──────────────────────────────────────────────


@router.post("/episodes", status_code=201)
def create_episode(body: EpisodeCreate, user: dict = Depends(get_current_user)):
    """第一步：提交 manifest，登记一个待上传的采集包。返回需要上传的文件清单。"""
    with get_db() as db:
        return service.create_episode(db, user, body.assignment_id, body.manifest)


@router.put("/episodes/{episode_pk}/files/{filename:path}")
async def upload_episode_file(episode_pk: str, filename: str, request: Request,
                              user: dict = Depends(get_current_user)):
    """第二步：逐个上传文件，请求体就是文件内容。服务端按 manifest 里的 sha256 和大小校验，不符即丢弃。

    单个文件可以重传（覆盖）。分片与断点续传尚未实现。
    """
    if not fmt.is_safe_filename(filename):
        raise HTTPException(status_code=400, detail="Invalid file name")
    with get_db() as db:
        episode = service.get_episode_for(db, user, episode_pk)
        if episode["uploader_id"] != user["id"]:
            raise HTTPException(status_code=404, detail="Episode not found")
        if episode["status"] != service.STATUS_UPLOADING:
            raise HTTPException(status_code=409, detail="Episode is already finalized")
        manifest = fmt.parse_manifest(json.loads(episode["manifest_json"]))
    expected = manifest.files.get(filename)
    if expected is None:
        raise HTTPException(status_code=400, detail="File is not listed in the manifest")
    limit = MAX_FILE_BYTES if expected["size_bytes"] is None else min(MAX_FILE_BYTES, expected["size_bytes"])
    if expected["size_bytes"] is not None and expected["size_bytes"] > MAX_FILE_BYTES:
        raise HTTPException(status_code=413, detail="File exceeds the maximum allowed size")

    directory = Path(episode["storage_dir"])
    part = directory / f".{filename.replace('/', '__')}.part"
    digest = hashlib.sha256()
    size = 0
    try:
        with part.open("wb") as out:
            async for chunk in request.stream():
                size += len(chunk)
                if size > limit:
                    raise HTTPException(status_code=413, detail="File is larger than declared in the manifest")
                digest.update(chunk)
                out.write(chunk)
        if expected["size_bytes"] is not None and size != expected["size_bytes"]:
            raise HTTPException(status_code=422, detail="File size does not match the manifest")
        if digest.hexdigest() != expected["sha256"]:
            raise HTTPException(status_code=422, detail="File sha256 does not match the manifest")
        (directory / filename).parent.mkdir(parents=True, exist_ok=True)
        os.replace(part, directory / filename)
    finally:
        part.unlink(missing_ok=True)

    with get_db() as db:
        service.record_file(db, episode, filename, digest.hexdigest(), size)
        return service.episode_upload_view(db, episode)


@router.post("/episodes/{episode_pk}/finalize")
def finalize_episode(episode_pk: str, user: dict = Depends(get_current_user)):
    """第三步：定稿。校验文件齐全后立即自动质检，通过则记入有效时长台账。"""
    with get_db() as db:
        episode = service.get_episode_for(db, user, episode_pk)
        if episode["uploader_id"] != user["id"]:
            raise HTTPException(status_code=404, detail="Episode not found")
        if episode["status"] != service.STATUS_UPLOADING:
            raise HTTPException(status_code=409, detail="Episode is already finalized")
        result = service.finalize_episode(db, episode)
    log_audit("collection.episode.finalize", user_id=user["id"], resource=episode_pk, details=result["status"])
    return result


@router.delete("/episodes/{episode_pk}", status_code=204)
def abandon_episode(episode_pk: str, user: dict = Depends(get_current_user)):
    """放弃一个还没传完的采集包。"""
    with get_db() as db:
        episode = service.get_episode_for(db, user, episode_pk)
        service.abandon_episode(db, episode)


@router.get("/episodes")
def list_episodes(task_id: Optional[str] = Query(None), status: Optional[str] = Query(None),
                  all_uploaders: bool = Query(False, description="管理员查看全部采集包"),
                  limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0),
                  user: dict = Depends(get_current_user)):
    where, params = [], []
    if not (all_uploaders and service.is_admin(user)):
        where.append("uploader_id = ?")
        params.append(user["id"])
    if task_id:
        where.append("task_id = ?")
        params.append(task_id)
    if status:
        where.append("status = ?")
        params.append(status)
    clause = ("WHERE " + " AND ".join(where)) if where else ""
    with get_db() as db:
        total = db.execute(f"SELECT COUNT(*) AS c FROM collection_episodes {clause}", params).fetchone()["c"]
        rows = db.execute(
            f"SELECT * FROM collection_episodes {clause} ORDER BY created_at DESC, id LIMIT ? OFFSET ?",
            (*params, limit, offset)).fetchall()
    return {"total": total, "episodes": [service.episode_to_dict(r) for r in rows]}


@router.get("/episodes/{episode_pk}")
def get_episode(episode_pk: str, user: dict = Depends(get_current_user)):
    """采集包详情：完整质检报告、状态流转记录、对应的台账条目。"""
    with get_db() as db:
        episode = service.get_episode_for(db, user, episode_pk)
        events = db.execute(
            "SELECT from_status, to_status, actor_id, note, created_at FROM collection_episode_events "
            "WHERE episode_pk = ? ORDER BY created_at, rowid", (episode_pk,)).fetchall()
        ledger = db.execute("SELECT * FROM collection_ledger WHERE episode_pk = ? ORDER BY seq",
                            (episode_pk,)).fetchall()
    result = service.episode_to_dict(episode, include_report=True)
    result["events"] = [dict(e) for e in events]
    result["ledger_entries"] = [dict(entry) for entry in ledger]
    return result


@router.post("/episodes/{episode_pk}/review")
def review_episode(episode_pk: str, body: ReviewRequest, admin: dict = Depends(require_role("admin"))):
    """人工复核：把待复核的采集包判为通过或拒收；也可以撤销一个已通过的采集包（台账冲销）。"""
    with get_db() as db:
        result = service.review_episode(db, admin, episode_pk, body.decision, body.note)
    log_audit("collection.episode.review", user_id=admin["id"], resource=episode_pk,
              details=json.dumps({"decision": body.decision, "note": body.note}, ensure_ascii=False))
    return result


# ─── 有效时长台账 ────────────────────────────────────────


@router.get("/ledger")
def list_ledger(collector_id: Optional[str] = Query(None, description="管理员按采集员筛选"),
                task_id: Optional[str] = Query(None),
                limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0),
                user: dict = Depends(get_current_user)):
    """有效时长台账。采集员只能看自己的；管理员可以看全部或按采集员筛选。只记账，不涉及支付。"""
    target = collector_id if service.is_admin(user) else user["id"]
    where, params = [], []
    if target:
        where.append("collector_id = ?")
        params.append(target)
    if task_id:
        where.append("task_id = ?")
        params.append(task_id)
    clause = ("WHERE " + " AND ".join(where)) if where else ""
    with get_db() as db:
        rows = db.execute(f"SELECT * FROM collection_ledger {clause} ORDER BY seq DESC LIMIT ? OFFSET ?",
                          (*params, limit, offset)).fetchall()
        summary = service.ledger_summary(db, collector_id=target, task_id=task_id)
    return {"summary": summary, "entries": [dict(r) for r in rows]}


# ─── 导出 ────────────────────────────────────────────────


@router.post("/tasks/{task_id}/exports", status_code=201)
def create_export(task_id: str, body: ExportCreate, admin: dict = Depends(require_role("admin"))):
    """把任务下通过质检的采集包导出成数据集，并生成该批次的质量报告。

    默认不纳入已经交付给同一 buyer_ref 的采集包，避免同一份数据重复交付。
    """
    export_id = new_id("cexp")
    with get_db() as db:
        task_row = db.execute("SELECT * FROM collection_tasks WHERE id = ?", (task_id,)).fetchone()
        if not task_row:
            raise HTTPException(status_code=404, detail="Task not found")
        task = service.task_to_dict(task_row)
        finalized = [dict(r) for r in db.execute(
            "SELECT * FROM collection_episodes WHERE task_id = ? AND status != 'uploading' ORDER BY created_at, id",
            (task_id,))]
        delivered = {r["episode_pk"] for r in db.execute(
            """SELECT i.episode_pk FROM collection_export_items i JOIN collection_exports x ON x.id = i.export_id
               WHERE x.task_id = ? AND x.buyer_ref = ? AND x.status = 'completed'""", (task_id, body.buyer_ref))}

    for e in finalized:
        e["qc_report"] = json.loads(e["qc_report_json"]) if e.get("qc_report_json") else None
        e["manifest"] = json.loads(e["manifest_json"])
    passed = [e for e in finalized if e["status"] == service.STATUS_PASSED]
    selected = passed if body.include_delivered else [e for e in passed if e["id"] not in delivered]
    if not selected:
        raise HTTPException(status_code=409, detail="No passed episodes are available for export")

    out_root = export_dir(export_id)
    dataset_dir = out_root / "lerobot_v3"
    try:
        summary = export_lerobot_v3(out_dir=dataset_dir, task=task, episodes=selected,
                                    raw_dir=(out_root / "raw") if body.include_raw else None)
    except ExportError as exc:
        shutil.rmtree(out_root, ignore_errors=True)
        raise HTTPException(status_code=422, detail=f"Export failed: {exc}") from exc

    created_at = now_iso()
    report = build_quality_report(
        task=task, all_episodes=finalized, included=selected, export_summary=summary, export_id=export_id,
        buyer_ref=body.buyer_ref, generated_at=created_at, already_delivered=len(passed) - len(selected))
    (out_root / "quality_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_root / "quality_report.md").write_text(render_markdown(report), encoding="utf-8")

    with get_db() as db:
        db.execute(
            """INSERT INTO collection_exports
               (id, task_id, format, buyer_ref, status, episode_count, total_frames, total_duration_s, output_dir,
                quality_report_json, created_by, created_at) VALUES (?, ?, ?, ?, 'completed', ?, ?, ?, ?, ?, ?, ?)""",
            (export_id, task_id, body.format, body.buyer_ref, summary["total_episodes"], summary["total_frames"],
             summary["total_duration_s"], str(out_root), json.dumps(report, ensure_ascii=False), admin["id"],
             created_at))
        db.executemany(
            "INSERT INTO collection_export_items (export_id, episode_pk, episode_index) VALUES (?, ?, ?)",
            [(export_id, item["episode_pk"], item["episode_index"]) for item in summary["items"]])
    log_audit("collection.export.create", user_id=admin["id"], resource=export_id,
              details=json.dumps({"task_id": task_id, "episodes": summary["total_episodes"]}))
    return _export_view(export_id, task_id, body.format, body.buyer_ref, summary["total_episodes"],
                        summary["total_frames"], summary["total_duration_s"], created_at, out_root)


def _export_view(export_id, task_id, export_format, buyer_ref, episodes, frames, duration_s, created_at, out_root):
    out_root = Path(out_root)
    files = []
    if out_root.is_dir():
        files = sorted(str(p.relative_to(out_root)) for p in out_root.rglob("*") if p.is_file())
    return {"id": export_id, "task_id": task_id, "format": export_format, "buyer_ref": buyer_ref,
            "episode_count": episodes, "total_frames": frames, "total_duration_s": duration_s,
            "created_at": created_at, "files": files}


def _get_export(export_id: str) -> dict:
    with get_db() as db:
        row = db.execute("SELECT * FROM collection_exports WHERE id = ?", (export_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Export not found")
    return dict(row)


@router.get("/exports")
def list_exports(task_id: Optional[str] = Query(None), admin: dict = Depends(require_role("admin"))):
    with get_db() as db:
        if task_id:
            rows = db.execute("SELECT * FROM collection_exports WHERE task_id = ? ORDER BY created_at DESC",
                              (task_id,)).fetchall()
        else:
            rows = db.execute("SELECT * FROM collection_exports ORDER BY created_at DESC").fetchall()
    return {"exports": [
        {k: r[k] for k in ("id", "task_id", "format", "buyer_ref", "status", "episode_count", "total_frames",
                           "total_duration_s", "created_at")} for r in rows]}


@router.get("/exports/{export_id}")
def get_export(export_id: str, admin: dict = Depends(require_role("admin"))):
    x = _get_export(export_id)
    return _export_view(x["id"], x["task_id"], x["format"], x["buyer_ref"], x["episode_count"], x["total_frames"],
                        x["total_duration_s"], x["created_at"], x["output_dir"])


@router.get("/exports/{export_id}/quality-report")
def get_quality_report(export_id: str, admin: dict = Depends(require_role("admin"))):
    return json.loads(_get_export(export_id)["quality_report_json"])


@router.get("/exports/{export_id}/download")
def download_export(export_id: str, background: BackgroundTasks, admin: dict = Depends(require_role("admin"))):
    """把导出目录（数据集 + 质量报告）打成 zip 下载。"""
    x = _get_export(export_id)
    out_root = Path(x["output_dir"])
    if not out_root.is_dir():
        raise HTTPException(status_code=410, detail="Export files are no longer available")
    tmp_dir = tempfile.mkdtemp(prefix="rwc-export-")
    archive = shutil.make_archive(str(Path(tmp_dir) / export_id), "zip", root_dir=out_root)
    background.add_task(shutil.rmtree, tmp_dir, ignore_errors=True)
    log_audit("collection.export.download", user_id=admin["id"], resource=export_id)
    return FileResponse(archive, media_type="application/zip", filename=f"{export_id}.zip")
