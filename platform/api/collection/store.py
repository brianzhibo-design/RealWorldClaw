"""数据采集业务的表结构与存储位置。

所有表都以 `collection_` 开头，不动现有表（现有的 `devices` 表是物联网设备，与采集设备无关）。
表之间不建外键：主干已经把 SQLite 的外键检查关掉了，归属关系一律在业务代码里校验。
"""

from __future__ import annotations

import os
import uuid
from datetime import datetime, timezone
from pathlib import Path

from ..database import get_db

_DEFAULT_ROOT = Path(__file__).resolve().parent.parent.parent / "data" / "collection"

COLLECTION_TABLES_SQL = """
CREATE TABLE IF NOT EXISTS collection_operators (
    user_id TEXT PRIMARY KEY,
    operator_id TEXT UNIQUE NOT NULL,            -- 对外使用的采集员假名
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS collection_devices (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL,                      -- users.id
    model TEXT NOT NULL,                         -- 例如 claw-1
    serial TEXT UNIQUE NOT NULL,                 -- 即采集包 manifest 里的 device_id
    firmware_version TEXT NOT NULL,
    calibration_id TEXT,
    status TEXT NOT NULL DEFAULT 'active',       -- active / retired
    source_order_id TEXT,                        -- 制造这台设备的打印订单 orders.id（可空）
    notes TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_collection_devices_owner ON collection_devices(owner_id);

CREATE TABLE IF NOT EXISTS collection_tasks (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    instruction TEXT NOT NULL,                   -- 给采集员的操作指令，也是数据集里的任务描述
    scene_type TEXT NOT NULL,
    target_hours REAL NOT NULL,
    rate_cents_per_valid_hour INTEGER NOT NULL,
    currency TEXT NOT NULL DEFAULT 'CNY',
    device_models TEXT NOT NULL DEFAULT '[]',    -- JSON 数组；空 = 不限型号
    requirements TEXT NOT NULL DEFAULT '{}',     -- JSON；requirements.qc 覆盖质检阈值
    status TEXT NOT NULL DEFAULT 'open',         -- open / paused / closed
    created_by TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS collection_assignments (
    id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL,
    user_id TEXT NOT NULL,
    device_id TEXT NOT NULL,                     -- collection_devices.id
    status TEXT NOT NULL DEFAULT 'active',       -- active / released
    claimed_at TEXT NOT NULL,
    released_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_collection_assignments_user ON collection_assignments(user_id);
CREATE INDEX IF NOT EXISTS idx_collection_assignments_task ON collection_assignments(task_id);

CREATE TABLE IF NOT EXISTS collection_episodes (
    id TEXT PRIMARY KEY,
    episode_id TEXT UNIQUE NOT NULL,             -- manifest 里的 episode_id
    task_id TEXT NOT NULL,
    assignment_id TEXT NOT NULL,
    device_id TEXT NOT NULL,
    uploader_id TEXT NOT NULL,
    operator_id TEXT NOT NULL,
    status TEXT NOT NULL,                        -- uploading/uploaded/auto_qc_done/passed/rejected/needs_review
    schema_version TEXT NOT NULL,
    manifest_json TEXT NOT NULL,
    package_fingerprint TEXT NOT NULL,
    trajectory_fingerprint TEXT,
    storage_dir TEXT NOT NULL,
    size_bytes INTEGER NOT NULL DEFAULT 0,
    qc_report_json TEXT,
    qc_report_digest TEXT,
    qc_rules_version TEXT,
    measured_duration_s REAL NOT NULL DEFAULT 0, -- 质检实测的各路共同覆盖时长
    valid_duration_s REAL NOT NULL DEFAULT 0,    -- 计入台账的有效时长（未通过为 0）
    reviewed_by TEXT,
    review_note TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_collection_episodes_task ON collection_episodes(task_id, status);
CREATE INDEX IF NOT EXISTS idx_collection_episodes_uploader ON collection_episodes(uploader_id);
CREATE INDEX IF NOT EXISTS idx_collection_episodes_pkg ON collection_episodes(package_fingerprint);
CREATE INDEX IF NOT EXISTS idx_collection_episodes_traj ON collection_episodes(trajectory_fingerprint);

CREATE TABLE IF NOT EXISTS collection_episode_files (
    episode_pk TEXT NOT NULL,
    filename TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    size_bytes INTEGER NOT NULL,
    received_at TEXT NOT NULL,
    PRIMARY KEY (episode_pk, filename)
);
CREATE INDEX IF NOT EXISTS idx_collection_files_sha ON collection_episode_files(sha256);

CREATE TABLE IF NOT EXISTS collection_episode_events (
    id TEXT PRIMARY KEY,
    episode_pk TEXT NOT NULL,
    from_status TEXT,
    to_status TEXT NOT NULL,
    actor_id TEXT,                               -- users.id；系统自动流转时为空
    note TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_collection_events_episode ON collection_episode_events(episode_pk);

-- 有效时长台账：只追加，不修改、不删除。撤销用一条负数的 reversal 冲掉。
CREATE TABLE IF NOT EXISTS collection_ledger (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    id TEXT UNIQUE NOT NULL,
    collector_id TEXT NOT NULL,
    task_id TEXT NOT NULL,
    episode_pk TEXT NOT NULL,
    entry_type TEXT NOT NULL,                    -- credit / reversal
    valid_seconds REAL NOT NULL,
    rate_cents_per_valid_hour INTEGER NOT NULL,
    amount_cents INTEGER NOT NULL,
    currency TEXT NOT NULL,
    qc_report_digest TEXT NOT NULL,
    qc_rules_version TEXT NOT NULL,
    package_fingerprint TEXT NOT NULL,
    reason TEXT NOT NULL,
    created_by TEXT,                             -- 人工操作时是操作人；自动通过时为空
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_collection_ledger_collector ON collection_ledger(collector_id);
CREATE INDEX IF NOT EXISTS idx_collection_ledger_task ON collection_ledger(task_id);
CREATE INDEX IF NOT EXISTS idx_collection_ledger_episode ON collection_ledger(episode_pk);

CREATE TABLE IF NOT EXISTS collection_exports (
    id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL,
    format TEXT NOT NULL,
    buyer_ref TEXT NOT NULL DEFAULT '',          -- 交付对象的内部代号；同一对象不重复交付同一采集包
    status TEXT NOT NULL,                        -- completed / failed
    episode_count INTEGER NOT NULL DEFAULT 0,
    total_frames INTEGER NOT NULL DEFAULT 0,
    total_duration_s REAL NOT NULL DEFAULT 0,
    output_dir TEXT NOT NULL,
    quality_report_json TEXT,
    created_by TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_collection_exports_task ON collection_exports(task_id);

CREATE TABLE IF NOT EXISTS collection_export_items (
    export_id TEXT NOT NULL,
    episode_pk TEXT NOT NULL,
    episode_index INTEGER NOT NULL,
    PRIMARY KEY (export_id, episode_pk)
);
CREATE INDEX IF NOT EXISTS idx_collection_export_items_episode ON collection_export_items(episode_pk);
"""


def init_collection_tables() -> None:
    """建表（幂等）。在应用启动时调用。"""
    with get_db() as db:
        db.executescript(COLLECTION_TABLES_SQL)


def collection_root() -> Path:
    """采集包和导出物的落盘根目录。用环境变量 RWC_COLLECTION_DIR 指到大容量盘或挂载的对象存储。"""
    root = Path(os.environ.get("RWC_COLLECTION_DIR") or _DEFAULT_ROOT)
    root.mkdir(parents=True, exist_ok=True)
    return root


def episode_dir(episode_pk: str) -> Path:
    return collection_root() / "episodes" / episode_pk


def export_dir(export_id: str) -> Path:
    return collection_root() / "exports" / export_id


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:16]}"


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()
