"""对比录制：同一个任务录两批，事后用同一套判定线打分，给对比表出四个数。

- 普通录法（plain）：不让 agent 指导，录的时候不质检、不打回；每次示范录一条就算一条。
- 我们的录法（ours）：照现有流程——agent 给指令，每条录完质检，不合格请操作者重来（最多 max_attempts 次）。
- 判定线 `JudgingLine` 在开录之前写进 `judging_line.json`（连同它的 sha256），录完打分时重新读、重新核对，
  对不上就拒绝打分；两批用同一份 `ArmQCConfig`，“我们的录法”现场质检用的也是它。
- 四个数：合格条数比例、每条合格数据花的操作时间、同步误差、每个合格小时的估算成本。

**模拟里的结果只证明流水线走得通，不是证据**：模拟操作者的失误率、每次重来的耗时、费率都是写进判定线文件的假设值，
真机录制的数要换成实测，换算费率也要换成实际的。
"""

from __future__ import annotations

import hashlib
import json
import random
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from typing import Optional

from api.collection import arm_format as af
from api.collection.arm_qc import ArmQCConfig, ArmQCContext, VERDICT_PASSED, run_arm_qc
from .agent import Director, ScriptedModel, TaskSpec
from .recorder import EpisodeMeta, utc_now_iso
from .session import AttemptPlan, BenchSession, SimOperator, build_sim_rig

SCHEMA = "rwc-compare-spec/0.1"
PLAIN_AGENT = {"provider": "none", "model_id": "none", "fallback": False, "caption": ""}


@dataclass
class CostAssumptions:
    """估算每个合格小时的成本用的费率。都是占位，没有对照实际。"""

    operator_cny_per_hour: float = 60.0
    equipment_cny_per_hour: float = 10.0
    reset_overhead_s: float = 20.0  # 每次示范前后复位场景的时间
    agent_overhead_s: float = 4.0  # 我们的录法：听 agent 指令、看结果的时间（每次尝试）
    agent_cny_per_attempt: float = 0.0  # 大模型调用费；没接模型时为 0


@dataclass
class SimAssumptions:
    """模拟操作者的失误率（两批共用同一套随机序列）。"""

    bus_outage_rate: float = 0.12
    static_rate: float = 0.10
    seed: int = 7


@dataclass
class JudgingLine:
    task_kind: str = "wipe"
    task_goal: str = "把桌面上的污渍擦干净"
    n_tasks: int = 20  # 每批要示范的任务数
    max_attempts: int = 3  # 我们的录法每个任务最多尝试几次
    duration_range_s: tuple = (4.0, 60.0)
    qc: dict = field(default_factory=dict)  # ArmQCConfig 字段的覆盖值；空 = 全用默认
    cost: CostAssumptions = field(default_factory=CostAssumptions)
    sim: SimAssumptions = field(default_factory=SimAssumptions)

    def qc_config(self) -> ArmQCConfig:
        return ArmQCConfig.from_overrides(self.qc)

    def task(self) -> TaskSpec:
        return TaskSpec(
            f"compare-{self.task_kind}", self.task_kind, self.task_goal, duration_s=tuple(self.duration_range_s)
        )

    def to_dict(self) -> dict:
        d = asdict(self)
        d["duration_range_s"] = list(self.duration_range_s)
        d["qc_effective"] = asdict(self.qc_config())  # 把实际生效的全部阈值写出来，避免“默认值”事后变化
        return {"schema": SCHEMA, **d}

    @classmethod
    def from_dict(cls, data: dict) -> "JudgingLine":
        if data.get("schema") != SCHEMA:
            raise ValueError("不是 rwc-compare-spec/0.1 判定线文件")
        known = {f.name for f in fields(cls)}
        kw = {k: v for k, v in data.items() if k in known}
        kw["cost"] = CostAssumptions(**data.get("cost", {}))
        kw["sim"] = SimAssumptions(**data.get("sim", {}))
        kw["duration_range_s"] = tuple(kw.get("duration_range_s", (4.0, 60.0)))
        # 实际阈值以 qc_effective 为准：事后即使默认值被改，打分仍按开录前写下的数
        kw["qc"] = dict(data.get("qc_effective") or kw.get("qc") or {})
        return cls(**kw)


def freeze_judging_line(line: JudgingLine, out_dir: Path) -> str:
    """开录之前调用：写下判定线并返回它的 sha256。"""
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / "judging_line.json"
    if path.exists():
        raise FileExistsError("这个目录里已经有判定线了；判定线录完不改，换个目录重录")
    text = json.dumps(line.to_dict(), indent=1, ensure_ascii=False, sort_keys=True)
    path.write_text(text, encoding="utf-8")
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    (out_dir / "judging_line.sha256").write_text(digest + "\n", encoding="utf-8")
    return digest


def load_frozen_line(out_dir: Path) -> tuple[JudgingLine, str]:
    text = (out_dir / "judging_line.json").read_text(encoding="utf-8")
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    recorded = (out_dir / "judging_line.sha256").read_text().strip()
    if digest != recorded:
        raise ValueError("判定线文件和开录前记下的 sha256 对不上：录完不能改判定线")
    return JudgingLine.from_dict(json.loads(text)), digest


def _plan(line: JudgingLine, task_index: int, attempt: int) -> AttemptPlan:
    """第 task_index 个任务的第 attempt 次尝试，操作者出什么状况。两批对同一个任务的第一次尝试是同一个状况。"""
    rng = random.Random(line.sim.seed * 100003 + task_index * 31 + attempt)
    r = rng.random()
    kind = line.task_kind
    if r < line.sim.bus_outage_rate:
        return AttemptPlan(kind=kind, bus_outage_s=(3.0, 3.5))
    if r < line.sim.bus_outage_rate + line.sim.static_rate:
        return AttemptPlan(kind=kind, static=True)
    return AttemptPlan(kind=kind)


def _record_plain(line: JudgingLine, out_dir: Path) -> list[dict]:
    rig = build_sim_rig(seed=line.sim.seed)
    sync = _measure(rig)
    task, items = line.task(), []
    for k in range(line.n_tasks):
        eid = f"plain-{k + 1:03d}"
        op = SimOperator(rig, [_plan(line, k, 1)], seed=line.sim.seed + k * 10)
        button = op.prepare(None, 1)
        meta = EpisodeMeta(eid, task.task_id, task.goal, dict(PLAIN_AGENT), "op_plain", sync_measured=sync)
        path = rig.teach.teach(out_dir / eid, meta, button, gripper=getattr(op, "gripper", None))
        items.append({"task_index": k, "attempt": 1, "episode_id": eid, "path": str(path), "delivered": True})
    return items


def _record_ours(line: JudgingLine, out_dir: Path) -> list[dict]:
    rig = build_sim_rig(seed=line.sim.seed)
    sync = _measure(rig)
    from .agent import ConsoleSpeaker  # 不说话，只记录
    from .agent import RecordingSpeaker

    session = BenchSession(
        rig=rig,
        director=Director(ScriptedModel(), RecordingSpeaker(), max_attempts=line.max_attempts),
        operator=None,
        store_dir=out_dir,
        operator_id="op_ours",
        qc_config=line.qc_config(),
        sync_measured=sync,
    )
    del ConsoleSpeaker
    items = []
    task = line.task()
    for k in range(line.n_tasks):
        session.operator = SimOperator(
            rig, [_plan(line, k, a) for a in range(1, line.max_attempts + 1)], seed=line.sim.seed + k * 10
        )
        outcome = session.run_task(
            TaskSpec(f"{task.task_id}-{k + 1:03d}", task.kind, task.goal, duration_s=task.duration_s), replay=False
        )
        for a in outcome.attempts:
            items.append(
                {
                    "task_index": k,
                    "attempt": a.attempt,
                    "episode_id": a.episode_id,
                    "path": a.path,
                    "delivered": outcome.accepted and a.path == outcome.accepted_path,
                }
            )
    return items


def _measure(rig) -> dict:
    from .sync_probe import measure_sync

    return measure_sync(rig.fresh_cameras(), rig.clock, duration_s=4.0, wall_time=utc_now_iso)


def attempt_stats(rows: list[dict], n_tasks: int, max_attempts: int) -> dict:
    """按第几次尝试汇总合格率。rows 里每条要有 task_index、attempt、verdict。

    - by_attempt：每个序号（1..max(max_attempts, 实际最大序号)）的尝试次数、合格次数、合格率（没尝试过 = None）；
    - first_attempt_pass_ratio：第一次就合格的任务数 / 有第一次尝试的任务数；
    - cumulative_pass_ratio：累计到第 k 次，至少合格过一次的任务数 / 任务总数 n_tasks。
    """
    top = max([max_attempts] + [r["attempt"] for r in rows])
    by_attempt, cumulative = [], []
    first_pass_task = {}
    for r in rows:
        if r["verdict"] == VERDICT_PASSED:
            first_pass_task[r["task_index"]] = min(r["attempt"], first_pass_task.get(r["task_index"], r["attempt"]))
    for k in range(1, top + 1):
        tried = [r for r in rows if r["attempt"] == k]
        passed = sum(r["verdict"] == VERDICT_PASSED for r in tried)
        by_attempt.append(
            {
                "attempt": k,
                "tried": len(tried),
                "passed": passed,
                "pass_rate": round(passed / len(tried), 4) if tried else None,
            }
        )
        done = sum(1 for a in first_pass_task.values() if a <= k)
        cumulative.append(
            {"attempt": k, "tasks_passed_by_k": done, "ratio": round(done / n_tasks, 4) if n_tasks else None}
        )
    n_first = by_attempt[0]["tried"]
    return {
        "by_attempt": by_attempt,
        "first_attempt_pass_ratio": round(by_attempt[0]["passed"] / n_first, 4) if n_first else None,
        "cumulative_pass_ratio": cumulative,
    }


def _score(line: JudgingLine, items: list[dict], *, ours: bool) -> dict:
    cfg, c = line.qc_config(), line.cost
    task = line.task()
    n_tasks = line.n_tasks
    rows, valid_s, op_s = [], 0.0, 0.0
    qualified_delivered = 0
    sync_offsets = []
    fingerprints: dict[str, str] = {}  # 与 BenchSession._qc 同一套：按录制先后查轨迹重复，合格的才登记
    for it in items:
        ep = af.load_arm_episode(it["path"], verify_checksums=True)
        fp = af.arm_trajectory_fingerprint(ep)
        hits = [{"kind": "trajectory", "episode_id": fingerprints[fp]}] if fp and fp in fingerprints else []
        rep = run_arm_qc(
            ep,
            cfg,
            ArmQCContext(
                task_id=ep.manifest.raw.get("task_id"),
                operator_id="op_ours" if ours else "op_plain",
                expected_duration_s=task.duration_s,
                duplicate_hits=hits,
                episode_wall_time=ep.manifest.started_at,
            ),
        )
        if fp and rep["verdict"] == VERDICT_PASSED:
            fingerprints[fp] = ep.manifest.episode_id
        ok = rep["verdict"] == VERDICT_PASSED
        dur = float(ep.manifest.duration_s)
        op_s += dur + c.reset_overhead_s + (c.agent_overhead_s if ours else 0.0)
        counted = it["delivered"] and ok  # 真正交付出去又合格的
        if counted:
            qualified_delivered += 1
            valid_s += float(rep["valid_duration_s"])
            sm = (ep.manifest.sync_measured or {}).get("cameras", {})
            if sm:
                sync_offsets.append(max(abs(v["offset_ms"]) for v in sm.values()))
        rows.append(
            {
                "episode_id": it["episode_id"],
                "task_index": it["task_index"],
                "attempt": it["attempt"],
                "verdict": rep["verdict"],
                "failed_checks": rep["failed_checks"],
                "delivered": it["delivered"],
                "valid_duration_s": rep["valid_duration_s"],
            }
        )
    n_ep = len(items)
    passed_all = sum(r["verdict"] == VERDICT_PASSED for r in rows)
    cost = op_s / 3600.0 * (c.operator_cny_per_hour + c.equipment_cny_per_hour) + (
        n_ep * c.agent_cny_per_attempt if ours else 0
    )
    q_hours = valid_s / 3600.0
    return {
        "episodes_recorded": n_ep,
        "tasks": n_tasks,
        "qualified_delivered": qualified_delivered,
        "qualified_ratio_per_task": round(qualified_delivered / n_tasks, 4),
        "qualified_ratio_per_episode": round(passed_all / n_ep, 4) if n_ep else None,
        "operator_s_total": round(op_s, 1),
        "operator_s_per_qualified": round(op_s / qualified_delivered, 1) if qualified_delivered else None,
        "sync_offset_ms_mean_abs": round(sum(sync_offsets) / len(sync_offsets), 3) if sync_offsets else None,
        "sync_offset_ms_max_abs": round(max(sync_offsets), 3) if sync_offsets else None,
        "qualified_hours": round(q_hours, 5),
        "cost_cny_total": round(cost, 2),
        "cost_cny_per_qualified_hour": round(cost / q_hours, 1) if q_hours > 0 else None,
        "attempt_stats": attempt_stats(rows, n_tasks, line.max_attempts if ours else 1),
        "episodes": rows,
    }


def run_comparison(out_dir: Path, line: Optional[JudgingLine] = None) -> dict:
    """模拟版：判定线先冻结，两批各录一遍，再用冻结的判定线打分。"""
    out_dir = Path(out_dir)
    digest = freeze_judging_line(line or JudgingLine(), out_dir)
    frozen, check = load_frozen_line(out_dir)  # 之后所有的判定都只读这一份
    plain_items = _record_plain(frozen, out_dir / "plain")
    ours_items = _record_ours(frozen, out_dir / "ours")
    frozen_again, digest_after = load_frozen_line(out_dir)  # 录完再核对一次
    if digest_after != digest:
        raise ValueError("录制期间判定线被改动")
    result = {
        "schema": "rwc-compare-result/0.1",
        "data_source": "simulation",
        "judging_line_sha256": digest,
        "judging_line": frozen.to_dict(),
        "plain": _score(frozen_again, plain_items, ours=False),
        "ours": _score(frozen_again, ours_items, ours=True),
        "note": "模拟结果只证明流水线走得通，不能当作证据；失误率、费率、复位耗时都是假设值。",
    }
    (out_dir / "compare_result.json").write_text(json.dumps(result, indent=1, ensure_ascii=False), encoding="utf-8")
    (out_dir / "compare_table.md").write_text(render_table(result), encoding="utf-8")
    return result


def _fmt(v, unit="") -> str:
    return "—" if v is None else f"{v}{unit}"


def _pct(v) -> str:
    return "—" if v is None else f"{v:.0%}"


def _attempt_cell(st: dict, k: int) -> str:
    if k >= len(st["by_attempt"]):
        return "—"
    a = st["by_attempt"][k]
    return "没有尝试" if not a["tried"] else f"{a['passed']}/{a['tried']}（{a['pass_rate']:.0%}）"


def _cum_cell(st: dict, k: int) -> str:
    return _pct(st["cumulative_pass_ratio"][k]["ratio"]) if k < len(st["cumulative_pass_ratio"]) else "—"


def render_table(result: dict) -> str:
    p, o = result["plain"], result["ours"]
    src = "模拟数据（不是证据）" if result["data_source"] == "simulation" else "真机录制"
    rows = [
        (
            "合格条数比例（合格交付条数 / 任务数）",
            f"{p['qualified_ratio_per_task']:.0%}",
            f"{o['qualified_ratio_per_task']:.0%}",
        ),
        (
            "每条合格数据的操作时间",
            _fmt(p["operator_s_per_qualified"], " 秒"),
            _fmt(o["operator_s_per_qualified"], " 秒"),
        ),
        (
            "同步误差（合格条的平均绝对值）",
            _fmt(p["sync_offset_ms_mean_abs"], " ms"),
            _fmt(o["sync_offset_ms_mean_abs"], " ms"),
        ),
        (
            "每个合格小时的估算成本",
            _fmt(p["cost_cny_per_qualified_hour"], " 元"),
            _fmt(o["cost_cny_per_qualified_hour"], " 元"),
        ),
        ("（参考）录了多少条", str(p["episodes_recorded"]), str(o["episodes_recorded"])),
    ]
    out = [
        f"# 对比录制结果 — {src}",
        "",
        f"判定线 sha256：`{result['judging_line_sha256']}`（开录前写下，录完核对过）",
        "",
        "| 指标 | 普通录法 | 我们的录法 |",
        "|---|---|---|",
    ]
    out += [f"| {a} | {b} | {c} |" for a, b, c in rows]
    out += [
        "",
        "按第几次尝试统计合格率（同一判定线）：",
        "",
        "| 尝试序号 | 普通录法 合格/尝试 | 我们的录法 合格/尝试 | 我们的录法 累计合格比例 |",
        "|---|---|---|---|",
    ]
    ps, os_ = p["attempt_stats"], o["attempt_stats"]
    for k in range(max(len(ps["by_attempt"]), len(os_["by_attempt"]))):
        out.append(f"| 第 {k + 1} 次 | {_attempt_cell(ps, k)} | {_attempt_cell(os_, k)} | {_cum_cell(os_, k)} |")
    out.append(
        f"| 第一次就合格的比例 | {_pct(ps['first_attempt_pass_ratio'])} | {_pct(os_['first_attempt_pass_ratio'])} | — |"
    )
    out += [
        "",
        f"说明：{result['note']}",
        "同步误差在两批用同一套测量；成本按判定线文件里的费率估算（占位，未核对）。",
        "",
    ]
    return "\n".join(out)
