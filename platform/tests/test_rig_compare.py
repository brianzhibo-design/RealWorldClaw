"""对比录制：判定线先冻结、两批同一套判定、四个数。模拟数据。"""

from __future__ import annotations

import json

import pytest

from rig import compare


@pytest.fixture(scope="module")
def result(tmp_path_factory):
    out = tmp_path_factory.mktemp("cmp")
    return out, compare.run_comparison(out, compare.JudgingLine(n_tasks=8))


def test_judging_line_is_written_before_recording_and_cannot_be_changed(result, tmp_path):
    out, res = result
    line, digest = compare.load_frozen_line(out)
    assert digest == res["judging_line_sha256"] and line.n_tasks == 8
    with pytest.raises(FileExistsError):
        compare.freeze_judging_line(line, out)  # 同目录不能再写
    (out / "judging_line.json").write_text(
        (out / "judging_line.json").read_text().replace('"n_tasks": 8', '"n_tasks": 9')
    )
    with pytest.raises(ValueError, match="sha256"):
        compare.load_frozen_line(out)  # 录完改了就拒绝打分


def test_both_batches_are_scored_with_the_same_effective_thresholds(result):
    _, res = result
    q = res["judging_line"]["qc_effective"]
    assert q["sync_fail_ms"] == 10.0 and q["min_duration_s"] == 3.0
    assert set(res["plain"]) == set(res["ours"])


def test_plain_batch_has_no_qc_or_retries_and_ours_does(result):
    _, res = result
    assert res["plain"]["episodes_recorded"] == 8 and all(e["attempt"] == 1 for e in res["plain"]["episodes"])
    assert res["ours"]["episodes_recorded"] >= 8 and any(e["attempt"] > 1 for e in res["ours"]["episodes"])
    assert res["data_source"] == "simulation" and "不能当作证据" in res["note"]


def test_the_four_numbers_are_there_and_consistent(result):
    _, res = result
    for b in ("plain", "ours"):
        r = res[b]
        assert 0 <= r["qualified_ratio_per_task"] <= 1
        assert r["operator_s_per_qualified"] > 0 and r["cost_cny_per_qualified_hour"] > 0
        assert r["sync_offset_ms_mean_abs"] is not None
        assert r["qualified_delivered"] == sum(e["delivered"] and e["verdict"] == "passed" for e in r["episodes"])
    # 我们的录法交付的都是现场质检通过的，用同一判定线事后打分也一样合格
    assert all(e["verdict"] == "passed" for e in res["ours"]["episodes"] if e["delivered"])
    # 普通录法照单全收，所以合格比例不会比我们高；操作时间/条不会比我们更少（重来计入了我们的总时间）
    assert res["ours"]["qualified_ratio_per_task"] >= res["plain"]["qualified_ratio_per_task"]


def test_first_attempt_has_the_same_mistakes_in_both_batches(result):
    _, res = result

    def first(b):
        return {e["task_index"]: e["verdict"] for e in res[b]["episodes"] if e["attempt"] == 1}

    plain, ours = first("plain"), first("ours")
    assert plain == ours


def test_table_and_json_are_written(result):
    out, res = result
    table = (out / "compare_table.md").read_text()
    assert "普通录法" in table and "我们的录法" in table and "不是证据" in table and res["judging_line_sha256"] in table
    assert json.loads((out / "compare_result.json").read_text())["schema"] == "rwc-compare-result/0.1"


def test_cli_compare_sim(tmp_path, capsys):
    from cli import rig_cli

    assert rig_cli.main(["compare-sim", "--out", str(tmp_path / "c"), "--n-tasks", "4"]) == 0
    assert "每个合格小时的估算成本" in capsys.readouterr().out


def _rows(spec):
    """spec: [(task_index, attempt, 是否合格)]"""
    return [{"task_index": t, "attempt": a, "verdict": "passed" if ok else "rejected"} for t, a, ok in spec]


def test_attempt_stats_without_retries():
    st = compare.attempt_stats(_rows([(0, 1, True), (1, 1, False), (2, 1, True), (3, 1, True)]), 4, 1)
    assert st["by_attempt"] == [{"attempt": 1, "tried": 4, "passed": 3, "pass_rate": 0.75}]
    assert st["first_attempt_pass_ratio"] == 0.75
    assert st["cumulative_pass_ratio"] == [{"attempt": 1, "tasks_passed_by_k": 3, "ratio": 0.75}]


def test_attempt_stats_with_retries():
    rows = _rows(
        [
            (0, 1, True),
            (1, 1, False),
            (1, 2, True),
            (2, 1, False),
            (2, 2, False),
            (2, 3, True),
            (3, 1, False),
            (3, 2, False),
            (3, 3, False),
        ]
    )
    st = compare.attempt_stats(rows, 4, 3)
    assert [(a["tried"], a["passed"]) for a in st["by_attempt"]] == [(4, 1), (3, 1), (2, 1)]
    assert st["by_attempt"][1]["pass_rate"] == pytest.approx(1 / 3, abs=1e-4)
    assert st["first_attempt_pass_ratio"] == 0.25
    assert [c["ratio"] for c in st["cumulative_pass_ratio"]] == [0.25, 0.5, 0.75]  # 任务 3 始终没合格


def test_attempt_stats_when_an_index_was_never_tried():
    st = compare.attempt_stats(_rows([(0, 1, True), (1, 1, True)]), 2, 3)  # 允许 3 次，实际全第一次过
    assert [a["tried"] for a in st["by_attempt"]] == [2, 0, 0]
    assert st["by_attempt"][1]["pass_rate"] is None and st["by_attempt"][2]["pass_rate"] is None
    assert [c["ratio"] for c in st["cumulative_pass_ratio"]] == [1.0, 1.0, 1.0]


def test_attempt_stats_empty_batch():
    st = compare.attempt_stats([], 0, 2)
    assert st["first_attempt_pass_ratio"] is None and st["cumulative_pass_ratio"][0]["ratio"] is None


def test_attempt_stats_are_in_result_and_report(result):
    out, res = result
    assert len(res["plain"]["attempt_stats"]["by_attempt"]) == 1
    ours = res["ours"]["attempt_stats"]
    assert (
        len(ours["by_attempt"]) == 3 and ours["cumulative_pass_ratio"][-1]["ratio"] >= ours["first_attempt_pass_ratio"]
    )
    assert ours["by_attempt"][0]["passed"] == sum(
        e["verdict"] == "passed" for e in res["ours"]["episodes"] if e["attempt"] == 1
    )
    table = (out / "compare_table.md").read_text()
    assert "按第几次尝试统计合格率" in table and "第一次就合格的比例" in table


def test_live_verdict_equals_scoring_verdict_and_retries_follow_failures(result):
    """“要不要重录”和“最后算不算合格”用同一套判定：现场质检报告与事后打分逐条一致，
    第 k+1 次的尝试数不超过第 k 次不合格、且还有次数可用的任务数。"""
    out, res = result
    ours = res["ours"]
    for e in ours["episodes"]:
        live = json.loads((out / "ours" / e["episode_id"] / "qc_report.json").read_text())
        assert live["verdict"] == e["verdict"], e["episode_id"]
    by_attempt = ours["attempt_stats"]["by_attempt"]
    max_attempts = res["judging_line"]["max_attempts"]
    for k in range(1, len(by_attempt)):
        failed_prev = by_attempt[k - 1]["tried"] - by_attempt[k - 1]["passed"]
        assert by_attempt[k]["tried"] <= failed_prev if k < max_attempts else by_attempt[k]["tried"] == 0


def test_scoring_applies_the_same_duplicate_check_to_both_batches(tmp_path):
    line = compare.JudgingLine(n_tasks=12, sim=compare.SimAssumptions(bus_outage_rate=0.0, static_rate=0.0))
    res = compare.run_comparison(tmp_path / "d", line)
    assert res["plain"]["qualified_delivered"] == 12 and res["ours"]["qualified_delivered"] == 12
    assert [a["tried"] for a in res["ours"]["attempt_stats"]["by_attempt"]] == [12, 0, 0]  # 全部第一次过，没有误判重复
